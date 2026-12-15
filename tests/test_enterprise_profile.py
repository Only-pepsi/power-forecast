import uuid

from app import db

TEST_ENTERPRISE_IDS = (990001, 990002)
CREDIT_A = "91350100M000100Y43"
CREDIT_B = "91350100M000100Y44"


def unique_username():
    return "pytest_prof_" + uuid.uuid4().hex[:10]


def make_password():
    return "Pytest_" + uuid.uuid4().hex + "!Aa1"


def make_registration(user_id, credit_code=CREDIT_A):
    password = make_password()
    return {
        "enterprise_name": "测试企业",
        "credit_code": credit_code,
        "contact_name": "张三",
        "contact_phone": "13800138000",
        "enterprise_user_id": str(user_id),
        "username": unique_username(),
        "password": password,
        "password_confirm": password,
    }


def register_and_login(app, client, user_id, credit_code=CREDIT_A):
    data = make_registration(user_id, credit_code)
    assert client.post("/register", data=data).status_code == 302
    response = client.post(
        "/login",
        data={"username": data["username"], "password": data["password"]},
    )
    assert response.status_code == 302
    return data


def enterprise_client(app, enterprise_id):
    test_client = app.test_client()
    with test_client.session_transaction() as session:
        session["user_id"] = 1
        session["username"] = "admin"
        session["role"] = "enterprise"
        session["enterprise_user_id"] = enterprise_id
    return test_client


def valid_profile(**overrides):
    data = {
        "enterprise_name": "测试企业A",
        "credit_code": CREDIT_A,
        "contact_name": "李四",
        "contact_phone": "13900139000",
        "industry": "制造业",
        "shift_system": "三班",
        "production_status": "正常",
        "alias": "A厂",
        "remark": "pytest",
    }
    data.update(overrides)
    return data


def test_enterprise_profile_requires_login(client):
    response = client.get("/api/enterprise/profile")
    assert response.status_code == 401
    assert response.get_json()["error"] == "unauthorized"


def test_enterprise_profile_admin_requires_user_id(logged_client):
    response = logged_client.get("/api/enterprise/profile")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_enterprise_profile_get_empty(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    response = client.get("/api/enterprise/profile")
    assert response.status_code == 200
    data = response.get_json()
    assert data["user_id"] == TEST_ENTERPRISE_IDS[0]
    assert data["enterprise_name"] is None
    assert data["completeness"] == {
        "filled": 0,
        "required": 7,
        "missing": [
            "enterprise_name",
            "credit_code",
            "contact_name",
            "contact_phone",
            "industry",
            "shift_system",
            "production_status",
        ],
        "complete": False,
    }


def test_enterprise_profile_update_success(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    response = client.put("/api/enterprise/profile", json=valid_profile())
    assert response.status_code == 200
    data = response.get_json()
    assert data["enterprise_name"] == "测试企业A"
    assert data["credit_code"] == CREDIT_A
    assert data["completeness"]["filled"] == 7
    assert data["completeness"]["missing"] == []
    assert data["completeness"]["complete"] is True

    loaded = client.get("/api/enterprise/profile").get_json()
    assert loaded["industry"] == "制造业"
    assert loaded["shift_system"] == "三班"
    assert loaded["production_status"] == "正常"
    assert loaded["alias"] == "A厂"
    assert loaded["remark"] == "pytest"


def test_enterprise_profile_cross_scope_forbidden(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])

    response = client.get(
        "/api/enterprise/profile?user_id=%s" % TEST_ENTERPRISE_IDS[1]
    )
    assert response.status_code == 403

    body = valid_profile(user_id=TEST_ENTERPRISE_IDS[1])
    response = client.put("/api/enterprise/profile", json=body)
    assert response.status_code == 403


def test_enterprise_profile_invalid_credit_code(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    response = client.put(
        "/api/enterprise/profile",
        json=valid_profile(credit_code="91350100M000100Y4I"),
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_credit_code"


def test_enterprise_profile_invalid_shift_and_status(app, temp_enterprises):
    client = enterprise_client(app, TEST_ENTERPRISE_IDS[0])

    response = client.put(
        "/api/enterprise/profile",
        json=valid_profile(shift_system="四班"),
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_shift_system"

    response = client.put(
        "/api/enterprise/profile",
        json=valid_profile(production_status="未知"),
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_production_status"


def test_enterprise_profile_admin_get_and_update(logged_client, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    response = logged_client.get(
        "/api/enterprise/profile?user_id=%s" % user_id
    )
    assert response.status_code == 200
    assert response.get_json()["user_id"] == user_id

    response = logged_client.put(
        "/api/enterprise/profile", json=valid_profile(user_id=user_id)
    )
    assert response.status_code == 200
    assert response.get_json()["enterprise_name"] == "测试企业A"

    response = logged_client.put(
        "/api/enterprise/profile", json=valid_profile()
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_enterprise_profile_duplicate_credit_code(app, temp_enterprises):
    first = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    assert first.put("/api/enterprise/profile", json=valid_profile()).status_code == 200

    second = enterprise_client(app, TEST_ENTERPRISE_IDS[1])
    response = second.put(
        "/api/enterprise/profile",
        json=valid_profile(enterprise_name="测试企业B"),
    )
    assert response.status_code == 409
    assert response.get_json()["error"] == "credit_code_exists"


def test_profile_page_enterprise_and_admin(
    app, client, logged_client, temp_enterprises
):
    register_and_login(app, client, TEST_ENTERPRISE_IDS[0])
    body = client.get("/profile").get_data(as_text=True)
    assert "企业用能档案" in body
    assert "profile-form" in body

    response = logged_client.get("/profile")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/enterprises")


def test_admin_enterprises_page(logged_client):
    body = logged_client.get("/admin/enterprises").get_data(as_text=True)
    assert "企业档案管理" in body
    assert "enterprise-body" in body


def test_admin_enterprises_api_search(logged_client, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    assert logged_client.put(
        "/api/enterprise/profile", json=valid_profile(user_id=user_id)
    ).status_code == 200

    response = logged_client.get(
        "/api/admin/enterprises?keyword=%s" % user_id
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["total"] == 1
    assert data["items"][0]["user_id"] == user_id
    assert data["items"][0]["enterprise_name"] == "测试企业A"
    assert data["items"][0]["completeness"]["complete"] is True


def test_admin_enterprises_api_requires_admin(app, client, temp_enterprises):
    response = client.get("/api/admin/enterprises")
    assert response.status_code == 401

    enterprise = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    response = enterprise.get("/api/admin/enterprises")
    assert response.status_code == 403


def test_admin_enterprise_edit_page(logged_client, temp_enterprises):
    user_id = TEST_ENTERPRISE_IDS[0]
    response = logged_client.get("/admin/enterprises/%s" % user_id)
    assert response.status_code == 200
    assert "企业档案编辑" in response.get_data(as_text=True)

    response = logged_client.get("/admin/enterprises/999999")
    assert response.status_code == 404


def test_admin_enterprise_edit_forbidden_for_enterprise(app, temp_enterprises):
    enterprise = enterprise_client(app, TEST_ENTERPRISE_IDS[0])
    response = enterprise.get(
        "/admin/enterprises/%s" % TEST_ENTERPRISE_IDS[0]
    )
    assert response.status_code == 403


def test_enterprise_overview_scope(app):
    client = enterprise_client(app, 1)
    response = client.get("/api/enterprise/overview")
    assert response.status_code == 200
    data = response.get_json()
    assert data["user_id"] == 1
    assert data["date_range"] == {"start": "2015-01-03", "end": "2016-08-31"}
    assert data["last_30_days"]["start"] == "2016-08-02"
    assert data["last_30_days"]["end"] == "2016-08-31"
    assert data["last_30_days"]["total_kwh"] == 14155
    assert data["total_kwh"] > 0


def test_enterprise_overview_admin_forbidden(logged_client):
    response = logged_client.get("/api/enterprise/overview")
    assert response.status_code == 403


def test_enterprise_overview_requires_login(client):
    response = client.get("/api/enterprise/overview")
    assert response.status_code == 401


def test_dashboard_role_branch(app, logged_client):
    enterprise = enterprise_client(app, 1)
    body = enterprise.get("/dashboard").get_data(as_text=True)
    assert "本企业概览" in body
    assert "/api/enterprise/overview" in body

    body = logged_client.get("/dashboard").get_data(as_text=True)
    assert "数据概览" in body
    assert "/api/overview" in body
