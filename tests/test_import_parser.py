import io

import pytest
from openpyxl import Workbook

from app import import_service


def csv_bytes(text, encoding="utf-8-sig"):
    return text.encode(encoding)


def test_parse_csv_utf8_sig_valid():
    data = csv_bytes(
        "record_date,power_kwh\n"
        "2016-08-30,123\n"
        "2016/8/31,456\n"
    )
    file_type, rows = import_service.parse_file("a.csv", data)
    assert file_type == "csv"
    assert len(rows) == 2
    assert all(row["error_code"] is None for row in rows)
    assert rows[0]["record_date"].isoformat() == "2016-08-30"
    assert rows[0]["power_kwh"] == 123
    assert rows[1]["record_date"].isoformat() == "2016-08-31"
    assert rows[0]["row_no"] == 2
    assert rows[1]["row_no"] == 3


def test_parse_csv_gbk_valid():
    data = csv_bytes(
        "record_date,power_kwh,备注\n2016-08-30,123,测试\n",
        encoding="gbk",
    )
    file_type, rows = import_service.parse_file("a.csv", data)
    assert file_type == "csv"
    assert rows[0]["error_code"] is None
    assert rows[0]["power_kwh"] == 123


def test_parse_csv_invalid_header():
    data = csv_bytes("date,kwh\n2016-08-30,123\n")
    with pytest.raises(import_service.ImportFileError) as exc:
        import_service.parse_file("a.csv", data)
    assert exc.value.code == "invalid_header"


def test_parse_csv_row_errors_and_blank_lines():
    data = csv_bytes(
        "record_date,power_kwh\n"
        "\n"
        "bad-date,100\n"
        "2016-09-01,100\n"
        "2016-08-30,abc\n"
        "2016-08-30,100\n"
        "2016-08-30,200\n"
        "2016-08-29,0\n"
    )
    _, rows = import_service.parse_file("a.csv", data)
    assert len(rows) == 6
    codes = [row["error_code"] for row in rows]
    assert codes == [
        "invalid_date",
        "date_out_of_range",
        "invalid_power_kwh",
        None,
        "duplicate_date",
        "invalid_power_kwh",
    ]
    assert rows[3]["row_no"] == 6
    assert rows[4]["row_no"] == 7


def test_parse_csv_too_many_rows(monkeypatch):
    monkeypatch.setattr(import_service, "MAX_ROWS", 1)
    data = csv_bytes(
        "record_date,power_kwh\n2016-08-30,1\n2016-08-31,2\n"
    )
    with pytest.raises(import_service.ImportFileError) as exc:
        import_service.parse_file("a.csv", data)
    assert exc.value.code == "too_many_rows"


def test_parse_file_type_and_size(monkeypatch):
    with pytest.raises(import_service.ImportFileError) as exc:
        import_service.parse_file("a.txt", b"abc")
    assert exc.value.code == "invalid_file_type"

    monkeypatch.setattr(import_service, "MAX_FILE_BYTES", 5)
    with pytest.raises(import_service.ImportFileError) as exc:
        import_service.parse_file("a.csv", b"123456")
    assert exc.value.code == "file_too_large"


def xlsx_bytes(rows):
    workbook = Workbook()
    worksheet = workbook.active
    for row in rows:
        worksheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def test_parse_xlsx_valid():
    data = xlsx_bytes([
        ["record_date", "power_kwh"],
        ["2016-08-30", 123],
        ["2016/8/31", "456"],
    ])
    file_type, rows = import_service.parse_file("a.xlsx", data)
    assert file_type == "xlsx"
    assert len(rows) == 2
    assert all(row["error_code"] is None for row in rows)
    assert rows[0]["record_date"].isoformat() == "2016-08-30"
    assert rows[1]["power_kwh"] == 456
    assert rows[0]["row_no"] == 2


def test_parse_xlsx_row_errors():
    data = xlsx_bytes([
        ["record_date", "power_kwh"],
        ["bad-date", 100],
        ["2016-08-30", "abc"],
        ["2016-08-30", 100],
        ["2016-08-30", 200],
    ])
    _, rows = import_service.parse_file("a.xlsx", data)
    assert [row["error_code"] for row in rows] == [
        "invalid_date",
        "invalid_power_kwh",
        None,
        "duplicate_date",
    ]


def test_parse_xlsx_invalid_file():
    with pytest.raises(import_service.ImportFileError) as exc:
        import_service.parse_file("a.xlsx", b"not-an-excel")
    assert exc.value.code == "invalid_file"
