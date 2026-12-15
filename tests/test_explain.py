from app import create_app

ALLOWED = {
    "lag_1",
    "lag_7",
    "lag_14",
    "roll_mean_7",
    "roll_std_7",
    "roll_mean_14",
    "roll_std_14",
    "year",
    "month",
    "day",
    "dow",
    "is_weekend",
    "is_month_start",
    "is_month_end",
    "quarter",
}


def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_explain_user1():
    response = client().get("/api/explain?user_id=1&base_date=2016-08-31")
    assert response.status_code == 200
    data = response.get_json()
    assert data["model"] == "lightgbm"
    assert data["train_end"] == "2016-05-31"
    assert data["target_date"] == "2016-09-01"
    assert data["excluded_feature"] == "user_id"
    assert 452.0 <= data["prediction_kwh"] <= 453.0
    assert len(data["top_features"]) == 10
    for item in data["top_features"]:
        assert item["feature"] in ALLOWED
        assert isinstance(item["shap"], float)


def test_explain_invalid_user():
    response = client().get("/api/explain?user_id=abc")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_explain_user_not_found():
    response = client().get("/api/explain?user_id=999999")
    assert response.status_code == 404
    assert response.get_json()["error"] == "user_not_found"


def test_explain_page(logged_client):
    response = logged_client.get("/explain")
    assert response.status_code == 200
    assert "预测归因" in response.get_data(as_text=True)
