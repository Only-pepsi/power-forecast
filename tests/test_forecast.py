from datetime import date, timedelta

from app import create_app


def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_forecast_normal():
    response = client().get("/api/forecast?user_id=1")
    assert response.status_code == 200
    data = response.get_json()
    assert data["model"] == "lightgbm"
    assert data["train_end"] == "2016-05-31"
    assert data["base_date"] == "2016-08-31"
    assert data["horizon"] == 7
    assert len(data["forecast"]) == 7
    assert len(data["history"]) == 60

    start = date(2016, 9, 1)
    for index, item in enumerate(data["forecast"]):
        assert item["date"] == (start + timedelta(days=index)).isoformat()
        assert isinstance(item["kwh"], int)
        assert item["kwh"] >= 1


def test_forecast_invalid_user_id():
    response = client().get("/api/forecast?user_id=abc")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_forecast_user_not_found():
    response = client().get("/api/forecast?user_id=999999")
    assert response.status_code == 404
    assert response.get_json()["error"] == "user_not_found"


def test_forecast_invalid_base_date():
    response = client().get("/api/forecast?user_id=1&base_date=2016/08/31")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_base_date"


def test_forecast_base_date_before_history():
    response = client().get("/api/forecast?user_id=1&base_date=2015-01-02")
    assert response.status_code == 400
    assert response.get_json()["error"] == "base_date_before_history"


def test_forecast_insufficient_history():
    response = client().get("/api/forecast?user_id=1&base_date=2015-01-03")
    assert response.status_code == 422
    assert response.get_json()["error"] == "insufficient_history"
