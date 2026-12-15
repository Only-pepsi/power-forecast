import uuid

from app import db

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


def query_one(app, sql, params=()):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()


def execute(app, sql, params=()):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
            conn.commit()


def test_register_page_public(client):
    response = client.get("/register")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "企业账号注册" in body
    assert "统一社会信用代码" in body


def test_login_page_has_register_link(client):
    body = client.get("/login").get_data(as_text=True)
    assert 'href="/register"' in body


def test_register_success_and_login(app, client, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    data = make_payload(user_id)

    response = register(client, data)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    row = query_one(
        app,
        "SELECT id, role, enterprise_user_id, status, password_hash "
        "FROM users WHERE username=%s",
        (data["username"],),
    )
    assert row is not None
    assert row[1] == "enterprise"
    assert row[2] == user_id
    assert row[3] == "active"
    assert data["password"] not in row[4]

    profile = query_one(
        app,
        "SELECT enterprise_name, credit_code, contact_name, contact_phone "
        "FROM enterprise_profile WHERE user_id=%s",
        (user_id,),
    )
    assert profile == (
        data["enterprise_name"],
        data["credit_code"],
        data["contact_name"],
        data["contact_phone"],
    )

    login = client.post(
        "/login",
        data={"username": data["username"], "password": data["password"]},
    )
    assert login.status_code == 302
    assert login.headers["Location"].endswith("/dashboard")
    with client.session_transaction() as session:
        assert session["role"] == "enterprise"
        assert session["enterprise_user_id"] == user_id

    last_login = query_one(
        app,
        "SELECT last_login_at FROM users WHERE username=%s",
        (data["username"],),
    )
    assert last_login[0] is not None


def test_register_duplicate_username(app, client, temp_enterprises):
    first = make_payload(TEST_ENTERPRISE_IDS[0])
    assert register(client, first).status_code == 302

    second = make_payload(
        TEST_ENTERPRISE_IDS[1],
        username=first["username"],
        credit_code="91350100M000100Y44",
    )
    response = register(client, second)
    assert response.status_code == 409
    assert "用户名已被注册" in response.get_data(as_text=True)


def test_register_enterprise_already_bound(app, client, temp_enterprises):
    first = make_payload(TEST_ENTERPRISE_IDS[0])
    assert register(client, first).status_code == 302

    second = make_payload(
        TEST_ENTERPRISE_IDS[0],
        credit_code="91350100M000100Y44",
    )
    response = register(client, second)
    assert response.status_code == 409
    assert "该企业已绑定账号" in response.get_data(as_text=True)


def test_register_user_not_found(app, client, temp_enterprises):
    data = make_payload(999999)
    response = register(client, data)
    assert response.status_code == 400
    assert "企业编号在 power_clean 中不存在" in response.get_data(as_text=True)


def test_register_password_mismatch(app, client, temp_enterprises):
    data = make_payload(password_confirm=make_password() + "x")
    response = register(client, data)
    assert response.status_code == 400
    assert "两次输入的密码不一致" in response.get_data(as_text=True)


def test_register_invalid_credit_code(app, client, temp_enterprises):
    data = make_payload(credit_code="123456")
    response = register(client, data)
    assert response.status_code == 400
    assert "统一社会信用代码" in response.get_data(as_text=True)


def test_register_invalid_phone(app, client, temp_enterprises):
    data = make_payload(contact_phone="12345")
    response = register(client, data)
    assert response.status_code == 400
    assert "手机号格式不正确" in response.get_data(as_text=True)


def test_disabled_account_cannot_login(app, client, temp_enterprises):
    data = make_payload()
    assert register(client, data).status_code == 302
    execute(
        app,
        "UPDATE users SET status='disabled' WHERE username=%s",
        (data["username"],),
    )

    response = client.post(
        "/login",
        data={"username": data["username"], "password": data["password"]},
    )
    assert response.status_code == 403
    assert "账号已被禁用" in response.get_data(as_text=True)
