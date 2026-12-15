from datetime import date

from app import db


def enterprise_client(app, enterprise_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["username"] = "admin"
        session["role"] = "enterprise"
        session["enterprise_user_id"] = enterprise_id
    return client


def query_one(app, sql, params=()):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()


def test_admin_audit_page_and_records(app, logged_client, temp_enterprises):
    client = enterprise_client(app, 990001)
    assert client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 100},
    ).status_code == 200
    assert client.put(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 200},
    ).status_code == 200

    page = logged_client.get("/admin/audit")
    assert page.status_code == 200
    assert "审计日志" in page.get_data(as_text=True)

    data = logged_client.get(
        "/api/admin/audit?user_id=990001"
    ).get_json()
    assert data["total"] == 2
    actions = [item["action"] for item in data["items"]]
    assert actions == ["update", "insert"]
    item = data["items"][0]
    assert item["user_id"] == 990001
    assert item["record_date"] == "2016-08-29"
    assert item["old_kwh"] == 100
    assert item["new_kwh"] == 200
    assert item["source"] == "manual"
    assert item["operator_username"] == "admin"


def test_audit_filters(app, logged_client, temp_enterprises):
    client = enterprise_client(app, 990001)
    client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 100},
    )
    client.put(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 200},
    )

    only_update = logged_client.get(
        "/api/admin/audit?user_id=990001&action=update"
    ).get_json()
    assert only_update["total"] == 1
    assert only_update["items"][0]["action"] == "update"

    only_manual = logged_client.get(
        "/api/admin/audit?user_id=990001&source=manual"
    ).get_json()
    assert only_manual["total"] == 2

    today = date.today().isoformat()
    by_date = logged_client.get(
        "/api/admin/audit?user_id=990001&start=%s&end=%s" % (today, today)
    ).get_json()
    assert by_date["total"] == 2

    empty = logged_client.get(
        "/api/admin/audit?user_id=990002"
    ).get_json()
    assert empty["total"] == 0


def test_audit_pagination(app, logged_client, temp_enterprises):
    client = enterprise_client(app, 990001)
    for record_date in ("2016-08-29", "2016-08-30"):
        client.post(
            "/api/enterprise/power",
            json={"record_date": record_date, "power_kwh": 100},
        )

    first = logged_client.get(
        "/api/admin/audit?user_id=990001&page=1&page_size=1"
    ).get_json()
    assert first["total"] == 2
    assert first["pages"] == 2
    assert len(first["items"]) == 1

    second = logged_client.get(
        "/api/admin/audit?user_id=990001&page=2&page_size=1"
    ).get_json()
    assert second["page"] == 2
    assert second["items"][0]["id"] < first["items"][0]["id"]


def test_audit_invalid_filters(app, logged_client):
    assert logged_client.get(
        "/api/admin/audit?action=drop"
    ).status_code == 400
    assert logged_client.get(
        "/api/admin/audit?source=sql"
    ).status_code == 400
    assert logged_client.get(
        "/api/admin/audit?start=2026-13-01"
    ).status_code == 400
    assert logged_client.get(
        "/api/admin/audit?start=2026-12-31&end=2026-12-01"
    ).status_code == 400


def test_enterprise_cannot_access_audit(app):
    client = enterprise_client(app, 990001)
    assert client.get("/api/admin/audit").status_code == 403
    assert client.get("/admin/audit").status_code == 403
