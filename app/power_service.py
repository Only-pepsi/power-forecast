import re
from datetime import date, datetime

from flask import current_app, has_app_context

from . import db

KWH_MIN = 1
KWH_MAX = 9999999


def analysis_date_bounds():
    if has_app_context():
        start = current_app.config.get("ANALYSIS_START_DATE", "2015-01-03")
        end = current_app.config.get("ANALYSIS_END_DATE", "2016-08-31")
    else:
        start, end = "2015-01-03", "2016-08-31"
    return parse_record_date(start), parse_record_date(end)


class RecordError(Exception):
    def __init__(self, code, message, status=400, requires_confirmation=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.requires_confirmation = requires_confirmation


def parse_record_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise RecordError(
        "invalid_record_date", "日期格式应为 YYYY-MM-DD 或 YYYY/M/D"
    )


def parse_power_kwh(value):
    if isinstance(value, bool):
        raise RecordError("invalid_power_kwh", "电量需为 1–9,999,999 的整数")
    if isinstance(value, int):
        kwh = value
    elif isinstance(value, float):
        if not value.is_integer():
            raise RecordError("invalid_power_kwh", "电量需为 1–9,999,999 的整数")
        kwh = int(value)
    else:
        text = str(value or "").strip()
        if not re.fullmatch(r"\d+", text):
            raise RecordError("invalid_power_kwh", "电量需为 1–9,999,999 的整数")
        kwh = int(text)
    if kwh < KWH_MIN or kwh > KWH_MAX:
        raise RecordError("invalid_power_kwh", "电量需为 1–9,999,999 的整数")
    return kwh


def validate_record(payload, need_kwh=True):
    record_date = parse_record_date((payload or {}).get("record_date"))
    date_min, date_max = analysis_date_bounds()
    if record_date < date_min or record_date > date_max:
        raise RecordError(
            "date_out_of_range",
            "日期需在 %s ~ %s 之间"
            % (date_min.isoformat(), date_max.isoformat()),
        )
    if not need_kwh:
        return record_date, None
    power_kwh = parse_power_kwh((payload or {}).get("power_kwh"))
    return record_date, power_kwh


def list_records(user_id, start, end, page=1, page_size=20):
    date_min, date_max = analysis_date_bounds()
    try:
        start_date = parse_record_date(start) if start else date_min
        end_date = parse_record_date(end) if end else date_max
    except RecordError:
        raise
    if start_date > end_date:
        raise RecordError("invalid_date_range", "开始日期不能晚于结束日期")
    return db.list_power_records(
        user_id, start_date, end_date, page, page_size
    )


def create_record(user_id, payload, operator_id):
    record_date, power_kwh = validate_record(payload)
    try:
        return db.create_power_record(
            user_id, record_date, power_kwh, operator_id
        )
    except db.RecordExists:
        raise RecordError("record_exists", "该日期记录已存在，请使用更新", 409)


def update_record(user_id, payload, operator_id):
    record_date, power_kwh = validate_record(payload)
    try:
        return db.update_power_record(
            user_id, record_date, power_kwh, operator_id
        )
    except db.RecordNotFound:
        raise RecordError("record_not_found", "该日期记录不存在", 404)


def delete_record(
    user_id, payload, operator_id, allow_global_max=False,
    confirm_text=None, reason=None,
):
    record_date, _ = validate_record(payload, need_kwh=False)
    reason = str(reason or "").strip()
    if allow_global_max:
        if str(confirm_text or "").strip() != "DELETE":
            raise RecordError(
                "confirmation_required",
                "删除全局最新日期需输入 DELETE 确认",
            )
        if not reason:
            raise RecordError(
                "reason_required",
                "删除全局最新日期必须填写原因",
            )
        if len(reason) > 200:
            raise RecordError(
                "reason_too_long",
                "删除原因不能超过 200 字",
            )
        note = "全局最新日期删除：%s" % reason
    else:
        note = ("单条删除：%s" % reason) if reason else "单条删除"
    try:
        return db.delete_power_record(
            user_id, record_date, operator_id, allow_global_max, note
        )
    except db.RecordNotFound:
        raise RecordError("record_not_found", "该日期记录不存在", 404)
    except db.GlobalMaxProtected:
        raise RecordError(
            "global_max_protected",
            "该记录涉及全局最新日期，删除需管理员确认",
            409,
            requires_confirmation=True,
        )
