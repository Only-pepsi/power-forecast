import json
import math
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "docs" / "backtest_results.json"


def load_results():
    return json.loads(RESULTS.read_text(encoding="utf-8"))


def test_protocol_windows():
    data = load_results()
    assert len(data["protocol"]["windows"]) == 9
    assert data["protocol"]["windows"][0] == "2016-06-29"
    assert data["protocol"]["windows"][-1] == "2016-08-24"
    assert data["protocol"]["main_start"] == "2016-06-29"
    assert data["protocol"]["main_end"] == "2016-08-30"


def test_common_sample_metrics():
    data = load_results()
    metrics = data["common_sample"]
    assert set(metrics) == {"mean", "seasonal_naive", "sarimax", "lightgbm"}
    for item in metrics.values():
        assert item["n_users"] == 100
        assert item["n_points"] == 6300
        for key in ("wape", "smape", "mae", "rmse"):
            assert math.isfinite(item[key])
        assert item["wape"] > 0


def test_horizon_and_windows():
    data = load_results()
    for model in ("mean", "seasonal_naive", "sarimax", "lightgbm"):
        assert len(data["common_horizon"][model]) == 7
        assert [item["horizon"] for item in data["common_horizon"][model]] == list(
            range(1, 8)
        )
        assert len(data["common_windows"][model]) == 9


def test_supplement_separate():
    data = load_results()
    assert set(data["supplement"]) == {
        "mean",
        "seasonal_naive",
        "sarimax",
        "lightgbm",
    }
    for item in data["supplement"].values():
        assert item["n_points"] > 0
