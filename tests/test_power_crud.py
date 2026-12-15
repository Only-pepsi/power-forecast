from app import db

TEST_ENTERPRISE_IDS = (990001, 990002)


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


def query_all(app, sql, params=()):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()


def test_create_update_delete_flow(app, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    client = enterprise_client(app, user_id)

    response = client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 123},
    )
    assert response.status_code == 200

    response = client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 123},
    )
    assert response.status_code == 409
    assert response.get_json()["error"] == "record_exists"

    response = client.put(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 456},
    )
    assert response.status_code == 200
    assert response.get_json()["changed"] is True

    response = client.put(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 456},
    )
    assert response.status_code == 200
    assert response.get_json()["changed"] is False

    response = client.delete(
        "/api/enterprise/power", json={"record_date": "2016-08-29"}
    )
    assert response.status_code == 200
    assert response.get_json()["old_kwh"] == 456

    response = client.delete(
        "/api/enterprise/power", json={"record_date": "2016-08-29"}
    )
    assert response.status_code == 404

    audits = query_all(
        app,
        "SELECT action, old_kwh, new_kwh FROM power_change_audit "
        "WHERE user_id=%s ORDER BY id",
        (user_id,),
    )
    assert list(audits) == [
        ("insert", None, 123),
        ("update", 123, 456),
        ("delete", 456, None),
    ]


def test_admin_can_operate_any_enterprise(app, logged_client, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[1]
    response = logged_client.post(
        "/api/enterprise/power",
        json={
            "user_id": user_id,
            "record_date": "2016-08-30",
            "power_kwh": 111,
        },
    )
    assert response.status_code == 200

    listing = logged_client.get(
        "/api/enterprise/power?user_id=%s" % user_id
    )
    assert listing.status_code == 200
    assert listing.get_json()["total"] == 2

    response = logged_client.put(
        "/api/enterprise/power",
        json={
            "user_id": user_id,
            "record_date": "2016-08-30",
            "power_kwh": 222,
        },
    )
    assert response.status_code == 200

    response = logged_client.delete(
        "/api/enterprise/power",
        json={"user_id": user_id, "record_date": "2016-08-30"},
    )
    assert response.status_code == 200
    assert response.get_json()["old_kwh"] == 222

    response = logged_client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-30", "power_kwh": 1},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_cross_scope_forbidden(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    other = TEST_ENTERPRISE_IDS[1]

    assert client.get(
        "/api/enterprise/power?user_id=%s" % other
    ).status_code == 403
    assert client.post(
        "/api/enterprise/power",
        json={"user_id": other, "record_date": "2016-08-30", "power_kwh": 1},
    ).status_code == 403
    assert client.put(
        "/api/enterprise/power",
        json={"user_id": other, "record_date": "2016-08-30", "power_kwh": 1},
    ).status_code == 403
    assert client.delete(
        "/api/enterprise/power",
        json={"user_id": other, "record_date": "2016-08-30"},
    ).status_code == 403


def test_invalid_payload_and_missing(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])

    response = client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-09-01", "power_kwh": 1},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "date_out_of_range"

    response = client.post(
        "/api/enterprise/power",
        json={"record_date": "bad", "power_kwh": 1},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_record_date"

    response = client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-30", "power_kwh": 0},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_power_kwh"

    assert client.put(
        "/api/enterprise/power",
        json={"record_date": "2016-08-30", "power_kwh": 1},
    ).status_code == 404
    assert client.delete(
        "/api/enterprise/power", json={"record_date": "2016-08-30"}
    ).status_code == 404

    response = client.get(
        "/api/enterprise/power?start=2016-08-31&end=2016-08-01"
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_date_range"


def test_global_max_protection(app, logged_client):
    before = query_one(
        app,
        "SELECT COUNT(*) FROM power_clean WHERE user_id=1",
    )[0]

    enterprise = enterprise_client(app, 1)
    response = enterprise.delete(
        "/api/enterprise/power", json={"record_date": "2016-08-31"}
    )
    assert response.status_code == 409
    assert response.get_json()["error"] == "global_max_protected"
    assert response.get_json()["requires_confirmation"] is True

    response = logged_client.delete(
        "/api/enterprise/power",
        json={"user_id": 1, "record_date": "2016-08-31"},
    )
    assert response.status_code == 409

    after = query_one(
        app,
        "SELECT COUNT(*) FROM power_clean WHERE user_id=1",
    )[0]
    assert after == before


def test_global_max_confirmation_requires_text_and_reason(app, logged_client):
    before = query_one(
        app,
        "SELECT COUNT(*) FROM power_clean WHERE user_id=1",
    )[0]
    base = {
        "user_id": 1,
        "record_date": "2016-08-31",
        "confirm_global_max": True,
    }
    cases = [
        ({}, "confirmation_required"),
        ({"confirm_text": "delete", "reason": "测试"}, "confirmation_required"),
        ({"confirm_text": "DELETE"}, "reason_required"),
        ({"confirm_text": "DELETE", "reason": "   "}, "reason_required"),
    ]
    for extra, error_code in cases:
        payload = dict(base)
        payload.update(extra)
        response = logged_client.delete(
            "/api/enterprise/power", json=payload
        )
        assert response.status_code == 400
        assert response.get_json()["error"] == error_code

    after = query_one(
        app,
        "SELECT COUNT(*) FROM power_clean WHERE user_id=1",
    )[0]
    assert after == before


def test_delete_audit_note_includes_reason(app, logged_client, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    response = logged_client.delete(
        "/api/enterprise/power",
        json={
            "user_id": user_id,
            "record_date": "2016-08-31",
            "confirm_global_max": True,
            "confirm_text": "DELETE",
            "reason": "测试原因",
        },
    )
    assert response.status_code == 200
    note = query_one(
        app,
        "SELECT note FROM power_change_audit "
        "WHERE user_id=%s AND action='delete' ORDER BY id DESC LIMIT 1",
        (user_id,),
    )[0]
    assert note == "全局最新日期删除：测试原因"


def test_analysis_date_window_config(app, temp_enterprises):
    app.config["ANALYSIS_START_DATE"] = "2016-08-30"
    app.config["ANALYSIS_END_DATE"] = "2016-08-31"
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])

    response = client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-29", "power_kwh": 100},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "date_out_of_range"

    response = client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-30", "power_kwh": 100},
    )
    assert response.status_code == 200


def test_list_pagination_and_filter(app, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    client = enterprise_client(app, user_id)
    for record_date in ("2016-08-27", "2016-08-28"):
        assert client.post(
            "/api/enterprise/power",
            json={"record_date": record_date, "power_kwh": 100},
        ).status_code == 200

    first_page = client.get(
        "/api/enterprise/power?page=1&page_size=1"
    ).get_json()
    assert first_page["total"] == 3
    assert first_page["pages"] == 3
    assert first_page["items"][0]["record_date"] == "2016-08-31"

    filtered = client.get(
        "/api/enterprise/power?start=2016-08-27&end=2016-08-28"
    ).get_json()
    assert filtered["total"] == 2
    assert filtered["items"][0]["record_date"] == "2016-08-28"
