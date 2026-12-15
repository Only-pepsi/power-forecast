import io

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


def upload(client, content, filename="a.csv", user_id=None):
    data = {"file": (io.BytesIO(content.encode("utf-8-sig")), filename)}
    if user_id is not None:
        data["user_id"] = str(user_id)
    return client.post(
        "/api/enterprise/import/preview",
        data=data,
        content_type="multipart/form-data",
    )


def commit(client, batch_id, user_id=None):
    payload = {"batch_id": batch_id}
    if user_id is not None:
        payload["user_id"] = user_id
    return client.post("/api/enterprise/import/commit", json=payload)


def cancel(client, batch_id, user_id=None):
    payload = {"batch_id": batch_id}
    if user_id is not None:
        payload["user_id"] = user_id
    return client.post("/api/enterprise/import/cancel", json=payload)


def query_one(app, sql, params=()):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()


def test_preview_does_not_write(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    before = query_one(
        app, "SELECT COUNT(*) FROM power_clean WHERE user_id=%s",
        (TEST_ENTERPRISE_IDS[0],),
    )[0]
    response = upload(
        client,
        "record_date,power_kwh\n2016-08-30,123\n2016-08-29,456\n",
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["batch"]["status"] == "preview"
    assert data["batch"]["valid_rows"] == 2
    assert data["batch"]["error_rows"] == 0
    assert data["preview"][0]["action"] == "insert"
    after = query_one(
        app, "SELECT COUNT(*) FROM power_clean WHERE user_id=%s",
        (TEST_ENTERPRISE_IDS[0],),
    )[0]
    assert after == before


def test_commit_upserts_and_audits(app, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    client = enterprise_client(app, user_id)
    preview = upload(
        client,
        "record_date,power_kwh\n2016-08-30,123\n2016-08-31,999\n",
    ).get_json()
    batch_id = preview["batch"]["batch_id"]

    response = commit(client, batch_id)
    assert response.status_code == 200
    data = response.get_json()
    assert data["inserted"] == 1
    assert data["updated"] == 1
    assert data["unchanged"] == 0
    assert data["skipped_errors"] == 0

    rows = query_one(
        app,
        "SELECT record_date, power_kwh FROM power_clean "
        "WHERE user_id=%s ORDER BY record_date",
        (user_id,),
    )
    assert rows is not None
    records = query_one(
        app,
        "SELECT GROUP_CONCAT(CONCAT(record_date, ':', power_kwh) ORDER BY record_date) "
        "FROM power_clean WHERE user_id=%s",
        (user_id,),
    )[0]
    assert "2016-08-30:123" in records
    assert "2016-08-31:999" in records

    audits = query_one(
        app,
        "SELECT action, old_kwh, new_kwh FROM power_change_audit "
        "WHERE user_id=%s ORDER BY id",
        (user_id,),
    )
    assert audits is not None
    audit_rows = []
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT action, old_kwh, new_kwh FROM power_change_audit "
                    "WHERE user_id=%s ORDER BY id",
                    (user_id,),
                )
                audit_rows = cur.fetchall()
    assert ("insert", None, 123) in audit_rows
    assert ("update", 101, 999) in audit_rows


def test_commit_twice_returns_409(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    preview = upload(
        client, "record_date,power_kwh\n2016-08-30,123\n"
    ).get_json()
    batch_id = preview["batch"]["batch_id"]
    assert commit(client, batch_id).status_code == 200

    response = commit(client, batch_id)
    assert response.status_code == 409
    assert response.get_json()["error"] == "batch_already_committed"


def test_commit_skips_error_rows(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    preview = upload(
        client,
        "record_date,power_kwh\n"
        "2016-08-30,123\n"
        "bad-date,456\n"
        "2016-08-29,0\n",
    ).get_json()
    assert preview["batch"]["error_rows"] == 2

    response = commit(client, preview["batch"]["batch_id"])
    assert response.status_code == 200
    data = response.get_json()
    assert data["inserted"] == 1
    assert data["skipped_errors"] == 2
    exists = query_one(
        app,
        "SELECT COUNT(*) FROM power_clean WHERE user_id=%s AND record_date='2016-08-30'",
        (TEST_ENTERPRISE_IDS[0],),
    )[0]
    assert exists == 1


def test_preview_reports_error_codes_and_rows(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    data = upload(
        client,
        "record_date,power_kwh\n"
        "bad-date,100\n"
        "2016-09-01,100\n"
        "2016-08-30,abc\n"
        "2016-08-30,100\n"
        "2016-08-30,200\n",
    ).get_json()
    assert data["batch"]["error_rows"] == 4
    assert [row["error_code"] for row in data["errors"]] == [
        "invalid_date",
        "date_out_of_range",
        "invalid_power_kwh",
        "duplicate_date",
    ]
    assert data["errors"][0]["row_no"] == 2
    assert data["errors"][3]["row_no"] == 6


def test_enterprise_cannot_commit_other_batch(app, temp_enterprises):
    owner = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    preview = upload(
        owner, "record_date,power_kwh\n2016-08-30,123\n"
    ).get_json()

    other = enterprise_client(app, TEST_ENTERPRISE_IDS[1])
    response = commit(other, preview["batch"]["batch_id"])
    assert response.status_code == 403


def test_admin_can_preview_and_commit_for_other(app, logged_client, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[1]
    preview = upload(
        logged_client,
        "record_date,power_kwh\n2016-08-30,321\n",
        user_id=user_id,
    ).get_json()
    assert preview["batch"]["user_id"] == user_id

    response = commit(
        logged_client, preview["batch"]["batch_id"], user_id=user_id
    )
    assert response.status_code == 200
    assert response.get_json()["inserted"] == 1


def test_batch_list_scope_and_detail(app, logged_client, temp_enterprises):
    owner = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    preview = upload(
        owner, "record_date,power_kwh\n2016-08-30,123\n"
    ).get_json()
    batch_id = preview["batch"]["batch_id"]

    own = owner.get("/api/enterprise/import/batches").get_json()
    assert own["total"] == 1

    other = enterprise_client(app, TEST_ENTERPRISE_IDS[1])
    assert other.get("/api/enterprise/import/batches").get_json()["total"] == 0
    assert other.get(
        "/api/enterprise/import/batches/%s" % batch_id
    ).status_code == 403

    detail = owner.get(
        "/api/enterprise/import/batches/%s" % batch_id
    ).get_json()
    assert detail["batch"]["batch_id"] == batch_id
    assert len(detail["preview"]) == 1

    admin_list = logged_client.get("/api/admin/imports").get_json()
    assert admin_list["total"] >= 1
    assert logged_client.get(
        "/api/admin/imports/%s" % batch_id
    ).status_code == 200


def test_cancel_batch(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    batch_id = upload(
        client, "record_date,power_kwh\n2016-08-30,123\n"
    ).get_json()["batch"]["batch_id"]

    response = cancel(client, batch_id)
    assert response.status_code == 200
    assert response.get_json()["status"] == "cancelled"
    assert commit(client, batch_id).status_code == 409


def test_invalid_file_type(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    response = upload(client, "record_date,power_kwh\n", filename="a.txt")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_file_type"
