import secrets
import uuid

from werkzeug.security import generate_password_hash

from app import db


def create_temp_user(app):
    username = "pytest_" + uuid.uuid4().hex[:8]
    password = secrets.token_urlsafe(12)
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, role) "
                    "VALUES (%s, %s, 'user')",
                    (username, generate_password_hash(password)),
                )
            conn.commit()
    return username, password


def delete_temp_user(app, username):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE username=%s", (username,))
            conn.commit()


def test_login_success(app, client):
    username, password = create_temp_user(app)
    try:
        response = client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/dashboard")
        with client.session_transaction() as session:
            assert session["username"] == username
    finally:
        delete_temp_user(app, username)


def test_login_wrong_password(app, client):
    username, _ = create_temp_user(app)
    try:
        response = client.post(
            "/login",
            data={"username": username, "password": "wrong-password"},
            follow_redirects=False,
        )
        assert response.status_code == 401
        assert "用户名或密码错误" in response.get_data(as_text=True)
    finally:
        delete_temp_user(app, username)


def test_dashboard_requires_login(client):
    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_logged_in_dashboard(logged_client):
    response = logged_client.get("/dashboard")
    assert response.status_code == 200


def test_logout(logged_client):
    response = logged_client.get("/logout")
    assert response.status_code == 302
    assert logged_client.get("/dashboard").status_code == 302
