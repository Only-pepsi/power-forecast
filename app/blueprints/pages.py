import json
from pathlib import Path

from flask import Blueprint, render_template, send_from_directory

pages_bp = Blueprint("pages", __name__)

ROOT = Path(__file__).resolve().parents[2]
FIGURES = ROOT / "docs" / "figures"


@pages_bp.get("/figures/<path:name>")
def figure(name):
    """图表只在 docs/figures 维护一份，回测脚本重跑即生效。"""
    return send_from_directory(FIGURES, name)


@pages_bp.get("/dashboard")
def dashboard():
    return render_template("dashboard.html")


@pages_bp.get("/trend")
def trend():
    return render_template("trend.html")


@pages_bp.get("/forecast")
def forecast():
    return render_template("forecast.html")


@pages_bp.get("/explain")
def explain():
    return render_template("explain.html")


@pages_bp.get("/stats")
def stats():
    return render_template("stats.html")


@pages_bp.get("/advice")
def advice():
    return render_template("advice.html")


@pages_bp.get("/backtest")
def backtest():
    data = None
    path = ROOT / "docs" / "backtest_results.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
    names = {
        "mean": "企业历史均值",
        "seasonal_naive": "季节朴素",
        "sarimax": "SARIMAX",
        "lightgbm": "LightGBM",
    }
    return render_template("backtest.html", data=data, names=names)
