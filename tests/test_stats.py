def test_stats_default_range(client):
    response = client.get("/api/stats?user_id=1")
    assert response.status_code == 200
    data = response.get_json()
    assert data["user_id"] == 1
    assert data["range"]["end"] == "2016-08-31"
    assert data["range"]["start"] == "2016-08-02"
    assert data["range"]["days"] == 30
    assert data["range"]["n_points"] == 30
    assert len(data["series"]) == 30
    assert data["metrics"]["total_kwh"] > 0
    assert data["metrics"]["max_kwh"] >= data["metrics"]["min_kwh"]
    assert data["peak"]["kwh"] == data["metrics"]["max_kwh"]
    assert data["trough"]["kwh"] == data["metrics"]["min_kwh"]
    assert data["peak"]["kwh"] == max(item["kwh"] for item in data["series"])


def test_stats_custom_range(client):
    response = client.get("/api/stats?user_id=1&start=2016-08-01&end=2016-08-10")
    assert response.status_code == 200
    data = response.get_json()
    assert data["range"]["days"] == 10
    assert data["range"]["n_points"] == 10
    assert data["range"]["start"] == "2016-08-01"
    assert data["series"][0]["date"] == "2016-08-01"


def test_stats_changes_structure(client):
    response = client.get("/api/stats?user_id=1")
    assert response.status_code == 200
    changes = response.get_json()["changes"]
    assert [item["key"] for item in changes] == ["range", "week", "month"]
    for item in changes:
        assert set(item["current"]) == {"start", "end", "total_kwh"}
        assert set(item["prev"]) == {"start", "end", "total_kwh"}
        assert item["change_kwh"] == item["current"]["total_kwh"] - item["prev"]["total_kwh"]


def test_stats_empty_range(client):
    response = client.get("/api/stats?user_id=1&start=2014-01-01&end=2014-01-05")
    assert response.status_code == 200
    data = response.get_json()
    assert data["range"]["n_points"] == 0
    assert data["series"] == []
    assert data["peak"] is None
    assert data["trough"] is None


def test_stats_invalid_user_id(client):
    response = client.get("/api/stats?user_id=abc")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_user_id"


def test_stats_user_not_found(client):
    response = client.get("/api/stats?user_id=999999")
    assert response.status_code == 404
    assert response.get_json()["error"] == "user_not_found"


def test_stats_invalid_date(client):
    response = client.get("/api/stats?user_id=1&start=2016-13-01")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_start"


def test_stats_invalid_range(client):
    response = client.get("/api/stats?user_id=1&start=2016-08-10&end=2016-08-01")
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_range"


def test_stats_page(logged_client):
    response = logged_client.get("/stats")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "统计汇总" in body
    assert 'href="/stats" class="active"' in body


def test_stats_page_requires_login(client):
    response = client.get("/stats")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
