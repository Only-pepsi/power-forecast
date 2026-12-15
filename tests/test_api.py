from app import create_app


def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_overview():
    response = client().get("/api/overview")
    assert response.status_code == 200
    data = response.get_json()
    assert data["enterprise_count"] == 1454
    assert data["date_range"] == {"start": "2015-01-03", "end": "2016-08-31"}
    assert data["last_30_days"]["start"] == "2016-08-02"
    assert data["last_30_days"]["end"] == "2016-08-31"
    assert data["total_kwh"] > 0
    assert data["last_30_days"]["total_kwh"] > 0


def test_trend_day_sample():
    response = client().get("/api/trend?user_id=1&granularity=day")
    assert response.status_code == 200
    data = response.get_json()
    assert data["granularity"] == "day"
    point = next(item for item in data["data"] if item["period"] == "2015-01-03")
    assert point["kwh"] == 3418


def test_trend_month_format():
    response = client().get("/api/trend?user_id=1&granularity=month")
    assert response.status_code == 200
    data = response.get_json()
    assert data["data"][0]["period"] == "2015-01"
    assert all(len(item["period"]) == 7 for item in data["data"])


def test_trend_invalid_user_id():
    response = client().get("/api/trend?user_id=abc&granularity=day")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_trend_user_not_found():
    response = client().get("/api/trend?user_id=999999&granularity=day")
    assert response.status_code == 404
    assert response.get_json()["error"] == "user_not_found"


def test_trend_invalid_granularity():
    response = client().get("/api/trend?user_id=1&granularity=week")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_granularity"
