import uuid

from flask import session

from app import db
from app.permissions import resolve_user_scope

TEST_ENTERPRISE_IDS = (990001, 990002)


def unique_username():
    return "pytest_ent_" + uuid.uuid4().hex[:10]


def make_password():
    return "Pytest_" + uuid.uuid4().hex + "!Aa1"


def make_payload(user_id=None, **overrides):
    password = make_password()
    data = {
        "enterprise_name": "测试企业",
        "credit_code": "91350100M000100Y43",
        "contact_name": "张三",
        "contact_phone": "13800138000",
        "enterprise_user_id": str(user_id or TEST_ENTERPRISE_IDS[0]),
        "username": unique_username(),
        "password": password,
        "password_confirm": password,
    }
    data.update(overrides)
    return data


def register(client, data):
    return client.post("/register", data=data, follow_redirects=False)


def register_and_login(app, client, temp_enterprises):
    data = make_payload(TEST_ENTERPRISE_IDS[0])
    assert register(client, data).status_code == 302
    response = client.post(
        "/login",
        data={"username": data["username"], "password": data["password"]},
    )
    assert response.status_code == 302
    return data


def test_admin_role_badge(logged_client):
    body = logged_client.get("/dashboard").get_data(as_text=True)
    assert "user-role" in body
    assert "管理员" in body


def test_enterprise_role_badge_and_scope_lock(app, client, temp_enterprises):
    register_and_login(app, client, temp_enterprises)
    body = client.get("/trend").get_data(as_text=True)
    assert "企业" in body
    assert 'value="%s"' % TEST_ENTERPRISE_IDS[0] in body
    assert "readonly" in body


def test_disabled_session_redirects(app, client, temp_enterprises):
    data = register_and_login(app, client, temp_enterprises)
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET status='disabled' WHERE username=%s",
                    (data["username"],),
                )
            conn.commit()

    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_resolve_scope_enterprise(app):
    with app.test_request_context("/"):
        session["user_id"] = 1
        session["role"] = "enterprise"
        session["enterprise_user_id"] = TEST_ENTERPRISE_IDS[0]

        user_id, error = resolve_user_scope()
        assert user_id == TEST_ENTERPRISE_IDS[0]
        assert error is None

        user_id, error = resolve_user_scope(str(TEST_ENTERPRISE_IDS[1]))
        assert user_id is None
        assert error[1] == 403


def test_resolve_scope_admin_requires_user_id(app):
    with app.test_request_context("/"):
        session["user_id"] = 1
        session["role"] = "admin"

        user_id, error = resolve_user_scope()
        assert user_id is None
        assert error[1] == 400

        user_id, error = resolve_user_scope("2")
        assert user_id == 2
        assert error is None


def test_resolve_scope_unknown_role(app):
    with app.test_request_context("/"):
        session["user_id"] = 1
        session["role"] = "user"

        user_id, error = resolve_user_scope()
        assert user_id is None
        assert error[1] == 403


ADMIN_PAGES = ("/admin/enterprises", "/admin/users", "/admin/imports", "/admin/audit")


def test_admin_pages_accessible(logged_client):
    for path in ADMIN_PAGES:
        response = logged_client.get(path)
        assert response.status_code == 200, path


def test_admin_pages_require_login(client):
    for path in ADMIN_PAGES:
        response = client.get(path)
        assert response.status_code == 302, path
        assert "/login" in response.headers["Location"]


def test_enterprise_admin_pages_forbidden(app, client, temp_enterprises):
    register_and_login(app, client, temp_enterprises)
    for path in ADMIN_PAGES:
        response = client.get(path)
        assert response.status_code == 403, path


def test_profile_routing(app, client, logged_client, temp_enterprises):
    register_and_login(app, client, temp_enterprises)
    assert client.get("/profile").status_code == 200

    response = logged_client.get("/profile")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/enterprises")


def test_data_page_roles(app, client, logged_client, temp_enterprises):
    register_and_login(app, client, temp_enterprises)
    assert client.get("/data").status_code == 200
    assert logged_client.get("/data").status_code == 200


def test_enterprise_nav_links(app, client, temp_enterprises):
    register_and_login(app, client, temp_enterprises)
    body = client.get("/dashboard").get_data(as_text=True)
    assert 'href="/profile"' in body
    assert 'href="/data"' in body
    assert 'href="/admin/enterprises"' not in body


def test_admin_nav_links(logged_client):
    body = logged_client.get("/dashboard").get_data(as_text=True)
    for path in ADMIN_PAGES:
        assert 'href="%s"' % path in body
    assert 'href="/profile"' not in body
