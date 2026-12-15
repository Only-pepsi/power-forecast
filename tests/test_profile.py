from app import create_app


def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_profile_roundtrip():
    test_client = client()
    original = test_client.get("/api/profile?user_id=1").get_json()
    try:
        saved = test_client.put(
            "/api/profile",
            json={"user_id": 1, "alias": "测试别名", "remark": "pytest"},
        )
        assert saved.status_code == 200
        assert saved.get_json()["alias"] == "测试别名"

        loaded = test_client.get("/api/profile?user_id=1")
        assert loaded.status_code == 200
        assert loaded.get_json()["alias"] == "测试别名"
        assert loaded.get_json()["remark"] == "pytest"
    finally:
        test_client.put(
            "/api/profile",
            json={
                "user_id": 1,
                "alias": original["alias"],
                "remark": original["remark"],
            },
        )


def test_profile_invalid_user():
    response = client().get("/api/profile?user_id=abc")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_profile_user_not_found():
    response = client().get("/api/profile?user_id=999999")
    assert response.status_code == 404
    assert response.get_json()["error"] == "user_not_found"
