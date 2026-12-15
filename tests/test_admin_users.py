import secrets

from werkzeug.security import generate_password_hash

from app import db


def create_account(app, enterprise_id, username, role="enterprise"):
    password = secrets.token_urlsafe(12)
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users "
                    "(username, password_hash, role, enterprise_user_id, "
                    "status, display_name) "
                    "VALUES (%s, %s, %s, %s, 'active', %s)",
                    (
                        username,
                        generate_password_hash(password),
                        role,
                        enterprise_id,
                        "临时测试账号",
                    ),
                )
                account_id = int(cur.lastrowid)
                cur.execute(
                    "INSERT INTO enterprise_profile "
                    "(user_id, enterprise_name) VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "enterprise_name=VALUES(enterprise_name)",
                    (enterprise_id, "临时测试企业"),
                )
            conn.commit()
    return account_id, password


def query_one(app, sql, params=()):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()


def test_admin_users_page_and_filters(app, logged_client, temp_enterprises):
    account_id, _ = create_account(app, 990001, "p4_user_990001")

    page = logged_client.get("/admin/users")
    assert page.status_code == 200
    assert "用户管理" in page.get_data(as_text=True)

    data = logged_client.get(
        "/api/admin/users?keyword=p4_user_990001&role=enterprise&status=active"
    ).get_json()
    assert data["total"] == 1
    item = data["items"][0]
    assert item["id"] == account_id
    assert item["username"] == "p4_user_990001"
    assert item["role"] == "enterprise"
    assert item["enterprise_user_id"] == 990001
    assert item["enterprise_name"] == "临时测试企业"
    assert item["status"] == "active"


def test_disable_and_enable_account(app, logged_client, temp_enterprises):
    account_id, password = create_account(app, 990001, "p4_toggle_990001")

    response = logged_client.put(
        "/api/admin/users/%s/status" % account_id,
        json={"status": "disabled"},
    )
    assert response.status_code == 200
    assert response.get_json()["changed"] is True
    assert query_one(
        app, "SELECT status FROM users WHERE id=%s", (account_id,)
    )[0] == "disabled"

    login_client = app.test_client()
    disabled_login = login_client.post(
        "/login", data={"username": "p4_toggle_990001", "password": password}
    )
    assert disabled_login.status_code == 403
    assert "账号已被禁用" in disabled_login.get_data(as_text=True)

    with login_client.session_transaction() as session:
        session["user_id"] = account_id
        session["username"] = "p4_toggle_990001"
        session["role"] = "enterprise"
        session["enterprise_user_id"] = 990001
    blocked = login_client.get("/data")
    assert blocked.status_code == 302
    assert "/login" in blocked.headers["Location"]

    with login_client.session_transaction() as session:
        session["user_id"] = account_id
        session["username"] = "p4_toggle_990001"
        session["role"] = "enterprise"
        session["enterprise_user_id"] = 990001
    blocked_api = login_client.post(
        "/api/enterprise/power",
        json={"record_date": "2016-08-30", "power_kwh": 1},
    )
    assert blocked_api.status_code == 401
    assert blocked_api.get_json()["error"] == "account_disabled"

    response = logged_client.put(
        "/api/admin/users/%s/status" % account_id,
        json={"status": "active"},
    )
    assert response.status_code == 200
    assert query_one(
        app, "SELECT status FROM users WHERE id=%s", (account_id,)
    )[0] == "active"

    active_login = app.test_client().post(
        "/login", data={"username": "p4_toggle_990001", "password": password}
    )
    assert active_login.status_code == 302


def test_protected_and_invalid_status_changes(app, logged_client):
    response = logged_client.put(
        "/api/admin/users/1/status", json={"status": "disabled"}
    )
    assert response.status_code == 409
    assert response.get_json()["error"] == "cannot_disable_self"

    response = logged_client.put(
        "/api/admin/users/999999/status", json={"status": "disabled"}
    )
    assert response.status_code == 404
    assert response.get_json()["error"] == "account_not_found"

    response = logged_client.put(
        "/api/admin/users/1/status", json={"status": "unknown"}
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_status"


def test_invalid_user_filters(app, logged_client):
    assert logged_client.get(
        "/api/admin/users?role=root"
    ).status_code == 400
    assert logged_client.get(
        "/api/admin/users?status=blocked"
    ).status_code == 400


def test_enterprise_cannot_access_admin_users(app):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["username"] = "ent"
        session["role"] = "enterprise"
        session["enterprise_user_id"] = 990001
    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/admin/users").status_code == 403
