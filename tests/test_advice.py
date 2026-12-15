from app import advice_service


def enterprise_client(app, enterprise_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["username"] = "admin"
        session["role"] = "enterprise"
        session["enterprise_user_id"] = enterprise_id
    return client


def sample_stats():
    return {
        "user_id": 1,
        "range": {
            "start": "2016-08-18",
            "end": "2016-08-22",
            "days": 5,
            "n_points": 5,
        },
        "metrics": {
            "total_kwh": 1000,
            "avg_kwh": 100.0,
            "min_kwh": 20,
            "max_kwh": 200,
            "std_kwh": 60.0,
        },
        "peak": {"date": "2016-08-20", "kwh": 200},
        "trough": {"date": "2016-08-22", "kwh": 20},
        "changes": [
            {
                "key": "range",
                "label": "本区间",
                "current": {"start": "2016-08-18", "end": "2016-08-22", "total_kwh": 1000},
                "prev": {"start": "2016-08-13", "end": "2016-08-17", "total_kwh": 400},
                "change_kwh": 600,
                "change_pct": 150.0,
            }
        ],
        "series": [
            {"date": "2016-08-18", "kwh": 300},
            {"date": "2016-08-19", "kwh": 250},
            {"date": "2016-08-20", "kwh": 200},
            {"date": "2016-08-21", "kwh": 150},
            {"date": "2016-08-22", "kwh": 100},
        ],
    }


def sample_attribution():
    return {
        "available": True,
        "base_date": "2016-08-22",
        "target_date": "2016-08-23",
        "model": "LightGBM",
        "top_features": [
            {"feature": "lag_1", "label": "前一日用电", "value": 100.0, "shap": 12.5},
            {"feature": "roll_mean_7", "label": "近 7 日均值", "value": 90.0, "shap": -8.2},
            {"feature": "dow", "label": "星期", "value": 0.0, "shap": 3.1},
        ],
    }


def test_build_advice_triggers_rules():
    result = advice_service.build_advice(sample_stats(), sample_attribution())
    codes = {item["code"] for item in result["advice"]}
    assert {"peak_high", "trough_low", "change_range",
            "consecutive_decline", "attribution_top"} <= codes
    levels = {item["level"] for item in result["advice"]}
    assert "warn" in levels
    assert "high" in levels
    assert "发现" in result["summary"]
    assert result["attribution"]["available"] is True


def test_build_advice_no_anomaly():
    stats = sample_stats()
    stats["metrics"]["avg_kwh"] = 100.0
    stats["peak"] = {"date": "2016-08-20", "kwh": 120}
    stats["trough"] = {"date": "2016-08-18", "kwh": 80}
    stats["changes"][0]["change_pct"] = 5.0
    stats["series"] = [
        {"date": "2016-08-18", "kwh": 100},
        {"date": "2016-08-19", "kwh": 101},
        {"date": "2016-08-20", "kwh": 102},
    ]
    result = advice_service.build_advice(
        stats, {"available": False, "reason": "该企业历史不足 14 天"}
    )
    codes = {item["code"] for item in result["advice"]}
    assert "peak_high" not in codes
    assert "trough_low" not in codes
    assert "consecutive_decline" not in codes
    assert "attribution_unavailable" in codes
    assert "未发现明显异常" in result["summary"]


def test_advice_api_for_user(app, logged_client):
    response = logged_client.get("/api/advice?user_id=1")
    assert response.status_code == 200
    data = response.get_json()
    assert data["user_id"] == 1
    assert data["range"]["n_points"] > 0
    assert data["metrics"]["total_kwh"] > 0
    assert isinstance(data["advice"], list) and data["advice"]
    assert "attribution" in data


def test_advice_api_enterprise_scope(app, temp_enterprises):
    client = enterprise_client(app, 990001)
    own = client.get("/api/advice")
    assert own.status_code == 200
    assert own.get_json()["user_id"] == 990001

    other = client.get("/api/advice?user_id=990002")
    assert other.status_code == 403


def test_advice_api_invalid_params(app, logged_client):
    assert logged_client.get("/api/advice").status_code == 400
    assert logged_client.get(
        "/api/advice?user_id=1&start=2026-13-01"
    ).status_code == 400
    assert logged_client.get(
        "/api/advice?user_id=1&start=2026-12-31&end=2026-12-01"
    ).status_code == 400
    assert logged_client.get("/api/advice?user_id=999999").status_code == 404


def test_advice_page_access(app, logged_client):
    response = logged_client.get("/advice")
    assert response.status_code == 200
    assert "规则建议" in response.get_data(as_text=True)

    enterprise = enterprise_client(app, 990001)
    assert enterprise.get("/advice").status_code == 200

    anonymous = app.test_client().get("/advice")
    assert anonymous.status_code == 302
    assert "/login" in anonymous.headers["Location"]
