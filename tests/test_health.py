from app import create_app


def test_health():
    app = create_app()
    app.config.update(TESTING=True)
    response = app.test_client().get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_index_redirects_to_login():
    app = create_app()
    app.config.update(TESTING=True)
    response = app.test_client().get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_index_redirects_to_dashboard_when_logged_in(logged_client):
    response = logged_client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")


def test_db_health():
    app = create_app()
    app.config.update(TESTING=True)
    response = app.test_client().get("/db-health")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "ok"
    for key in ("version", "charset", "time_zone", "now"):
        assert payload.get(key)
    assert payload["charset"] == "utf8mb4"
    assert payload["time_zone"] == "+08:00"
