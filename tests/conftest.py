from datetime import date

import pytest

from app import create_app, db

# 测试专用企业编号，仅用于临时写入并清理
TEST_ENTERPRISE_IDS = (990001, 990002)


def cleanup_temp_enterprises(app):
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                for user_id in TEST_ENTERPRISE_IDS:
                    cur.execute(
                        "DELETE FROM power_change_audit WHERE user_id=%s",
                        (user_id,),
                    )
                    cur.execute(
                        "DELETE FROM power_import_staging WHERE batch_id IN "
                        "(SELECT id FROM power_import_batch WHERE user_id=%s)",
                        (user_id,),
                    )
                    cur.execute(
                        "DELETE FROM power_import_batch WHERE user_id=%s",
                        (user_id,),
                    )
                    cur.execute(
                        "DELETE FROM users WHERE enterprise_user_id=%s", (user_id,)
                    )
                    cur.execute(
                        "DELETE FROM enterprise_profile WHERE user_id=%s", (user_id,)
                    )
                    cur.execute(
                        "DELETE FROM power_clean WHERE user_id=%s", (user_id,)
                    )
            conn.commit()


@pytest.fixture
def app():
    application = create_app()
    application.config.update(TESTING=True)
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def logged_client(app):
    test_client = app.test_client()
    with test_client.session_transaction() as session:
        session["user_id"] = 1
        session["username"] = "admin"
        session["role"] = "admin"
    return test_client


@pytest.fixture(scope="session", autouse=True)
def cleanup_temp_enterprises_boundary():
    application = create_app()
    application.config.update(TESTING=True)
    cleanup_temp_enterprises(application)
    yield
    cleanup_temp_enterprises(application)


@pytest.fixture
def temp_enterprises(app):
    cleanup_temp_enterprises(app)
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                for user_id in TEST_ENTERPRISE_IDS:
                    cur.execute(
                        "INSERT INTO power_clean (user_id, record_date, power_kwh) "
                        "VALUES (%s, %s, %s) "
                        "ON DUPLICATE KEY UPDATE power_kwh=VALUES(power_kwh)",
                        (user_id, date(2016, 8, 31), 100 + user_id % 100),
                    )
            conn.commit()
    try:
        yield TEST_ENTERPRISE_IDS
    finally:
        cleanup_temp_enterprises(app)
