import csv
import io
import os
from datetime import date

from openpyxl import load_workbook

from . import db, power_service

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 50000
DATE_HEADER = "record_date"
KWH_HEADER = "power_kwh"
ALLOWED_EXTENSIONS = {".csv": "csv", ".xlsx": "xlsx"}


class ImportFileError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _row(row_no, record_date, power_kwh, error_code, error_message, raw_line):
    return {
        "row_no": int(row_no),
        "record_date": record_date,
        "power_kwh": power_kwh,
        "error_code": error_code,
        "error_message": error_message,
        "raw_line": raw_line,
    }


def _normalize_header(value):
    return str(value or "").strip().lower().lstrip("\ufeff")


def _header_indexes(header):
    normalized = [_normalize_header(value) for value in header]
    try:
        date_idx = normalized.index(DATE_HEADER)
        kwh_idx = normalized.index(KWH_HEADER)
    except ValueError:
        raise ImportFileError(
            "invalid_header", "表头需包含 record_date、power_kwh"
        ) from None
    return date_idx, kwh_idx


def _is_blank(values):
    return all(value is None or str(value).strip() == "" for value in values)


def _build_row(row_no, values, date_idx, kwh_idx, seen_dates):
    raw_line = ",".join(
        "" if value is None else str(value) for value in values
    )[:500]
    date_raw = values[date_idx] if date_idx < len(values) else None
    kwh_raw = values[kwh_idx] if kwh_idx < len(values) else None

    if (
        date_raw is None
        or str(date_raw).strip() == ""
        or kwh_raw is None
        or str(kwh_raw).strip() == ""
    ):
        return _row(
            row_no, None, None, "missing_field",
            "缺少 record_date 或 power_kwh", raw_line,
        )

    try:
        record_date = power_service.parse_record_date(date_raw)
    except power_service.RecordError:
        return _row(
            row_no, None, None, "invalid_date",
            "日期格式应为 YYYY-MM-DD 或 YYYY/M/D", raw_line,
        )

    date_min, date_max = power_service.analysis_date_bounds()
    if record_date < date_min or record_date > date_max:
        return _row(
            row_no, record_date, None, "date_out_of_range",
            "日期需在 %s ~ %s 之间"
            % (date_min.isoformat(), date_max.isoformat()), raw_line,
        )

    try:
        power_kwh = power_service.parse_power_kwh(kwh_raw)
    except power_service.RecordError:
        return _row(
            row_no, record_date, None, "invalid_power_kwh",
            "电量需为 1–9,999,999 的整数", raw_line,
        )

    if record_date in seen_dates:
        return _row(
            row_no, record_date, power_kwh, "duplicate_date",
            "文件内日期重复", raw_line,
        )
    seen_dates.add(record_date)
    return _row(row_no, record_date, power_kwh, None, None, raw_line)


def _parse_csv(data):
    text = None
    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ImportFileError(
            "invalid_encoding", "CSV 需为 UTF-8 或 GBK 编码"
        )

    reader = csv.reader(io.StringIO(text))
    date_idx = kwh_idx = None
    rows = []
    seen_dates = set()
    for values in reader:
        line_no = reader.line_num
        if date_idx is None:
            if _is_blank(values):
                continue
            date_idx, kwh_idx = _header_indexes(values)
            continue
        if _is_blank(values):
            continue
        rows.append(_build_row(line_no, values, date_idx, kwh_idx, seen_dates))
        if len(rows) > MAX_ROWS:
            raise ImportFileError(
                "too_many_rows", "单个文件最多 50,000 行数据"
            )

    if date_idx is None:
        raise ImportFileError(
            "invalid_header", "文件为空或缺少表头 record_date、power_kwh"
        )
    return rows


def _parse_xlsx(data):
    try:
        workbook = load_workbook(
            io.BytesIO(data), read_only=True, data_only=True
        )
    except Exception:
        raise ImportFileError(
            "invalid_file", "Excel 文件无法解析，请确认是有效的 .xlsx"
        ) from None

    try:
        worksheet = workbook.active
        date_idx = kwh_idx = None
        rows = []
        seen_dates = set()
        for row_no, values in enumerate(
            worksheet.iter_rows(values_only=True), start=1
        ):
            if date_idx is None:
                if _is_blank(values):
                    continue
                date_idx, kwh_idx = _header_indexes(values)
                continue
            if _is_blank(values):
                continue
            rows.append(
                _build_row(row_no, values, date_idx, kwh_idx, seen_dates)
            )
            if len(rows) > MAX_ROWS:
                raise ImportFileError(
                    "too_many_rows", "单个文件最多 50,000 行数据"
                )
        if date_idx is None:
            raise ImportFileError(
                "invalid_header", "文件为空或缺少表头 record_date、power_kwh"
            )
        return rows
    finally:
        workbook.close()


def parse_file(filename, data):
    extension = os.path.splitext(filename or "")[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ImportFileError(
            "invalid_file_type", "仅支持 .csv 或 .xlsx 文件"
        )
    if len(data) > MAX_FILE_BYTES:
        raise ImportFileError("file_too_large", "文件不能超过 5 MB")
    if not data:
        raise ImportFileError("empty_file", "文件内容为空")

    file_type = ALLOWED_EXTENSIONS[extension]
    if file_type == "csv":
        rows = _parse_csv(data)
    else:
        rows = _parse_xlsx(data)
    return file_type, rows


def _decorate_valid_rows(user_id, rows):
    dated = [
        power_service.parse_record_date(row["record_date"])
        for row in rows
        if row.get("record_date")
    ]
    existing = {}
    if dated:
        existing = db.get_power_map(user_id, min(dated), max(dated))
    result = []
    for row in rows:
        record_date = power_service.parse_record_date(row["record_date"])
        old_kwh = existing.get(record_date)
        result.append(
            {
                "row_no": row["row_no"],
                "record_date": record_date.isoformat(),
                "power_kwh": row["power_kwh"],
                "action": "update" if old_kwh is not None else "insert",
                "old_kwh": old_kwh,
            }
        )
    return result


def _error_rows(rows):
    return [
        {
            "row_no": row["row_no"],
            "record_date": (
                row["record_date"].isoformat()
                if row.get("record_date")
                else None
            ),
            "power_kwh": row.get("power_kwh"),
            "error_code": row["error_code"],
            "error_message": row["error_message"],
            "raw_line": row["raw_line"],
        }
        for row in rows
        if row.get("error_code")
    ]


def preview_import(user_id, file_storage, operator_id):
    filename = os.path.basename(file_storage.filename or "upload")
    data = file_storage.read(MAX_FILE_BYTES + 1)
    file_type, rows = parse_file(filename, data)
    batch_info = db.create_import_batch(
        user_id, filename, file_type, rows, operator_id
    )
    valid_rows = [row for row in rows if not row.get("error_code")]
    errors = _error_rows(rows)
    preview = _decorate_valid_rows(user_id, valid_rows[:20])
    batch = db.get_import_batch(batch_info["batch_id"])
    return {
        "batch": batch,
        "preview": preview,
        "errors": errors[:100],
        "error_truncated": len(errors) > 100,
    }


def batch_detail(batch_id):
    batch = db.get_import_batch(batch_id)
    if batch is None:
        return None
    valid_rows = db.get_import_staging_rows(
        batch_id, valid_only=True, limit=50
    )
    errors = db.get_import_staging_rows(
        batch_id, only_errors=True, limit=200
    )
    return {
        "batch": batch,
        "preview": _decorate_valid_rows(batch["user_id"], valid_rows),
        "errors": errors,
        "error_truncated": batch["error_rows"] > len(errors),
    }
