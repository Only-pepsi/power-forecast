def test_all_pages(logged_client):
    for path in ("/", "/dashboard", "/trend", "/forecast", "/backtest", "/explain"):
        response = logged_client.get(path)
        assert response.status_code in (200, 302), path
        if path != "/":
            assert response.status_code == 200, path


def test_backtest_page_content(logged_client):
    body = logged_client.get("/backtest").get_data(as_text=True)
    assert "回测结果" in body
    assert "LightGBM" in body
    assert "WAPE" in body


def test_nav_active(logged_client):
    body = logged_client.get("/dashboard").get_data(as_text=True)
    assert 'href="/dashboard" class="active"' in body
