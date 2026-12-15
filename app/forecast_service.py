from datetime import timedelta
from pathlib import Path

import joblib
import pandas as pd
from flask import current_app

from core.features import make_row

from . import db

HORIZON = 7
MIN_HISTORY = 14
HISTORY_DAYS = 60
# 递归误差随步长放大：h=1 全用模型，之后每步降 0.25，最低 0.25（回测见 docs/backtest_results.md）
BLEND_STEP = 0.25
BLEND_FLOOR = 0.25


def blend_weight(step):
    """第 step 天（1 起）模型的组合权重。"""
    return max(BLEND_FLOOR, 1.0 - BLEND_STEP * (step - 1))


class ForecastError(Exception):
    """预测服务异常基类。"""


class ModelUnavailable(ForecastError):
    pass


class UserNotFound(ForecastError):
    pass


class InsufficientHistory(ForecastError):
    pass


class BaseDateError(ForecastError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


_CACHE = {}


def _load_bundle():
    path = Path(current_app.config["FORECAST_MODEL_PATH"])
    key = str(path)
    if key not in _CACHE:
        if not path.exists():
            raise ModelUnavailable()
        try:
            _CACHE[key] = joblib.load(path)
        except Exception:
            raise ModelUnavailable() from None
    return _CACHE[key]


def preload_model():
    """应用启动时预加载模型，避免首次请求超过 3 秒。"""
    try:
        _load_bundle()
    except ModelUnavailable:
        pass


def get_bundle():
    return _load_bundle()


def _predict_next(bundle, user_id, series, target_date):
    frame = pd.DataFrame(
        [make_row(user_id, series, target_date)], columns=bundle["features"]
    )
    return max(float(bundle["booster"].predict(frame)[0]), 1.0)


def forecast(user_id, base_date=None):
    max_date = db.get_max_date()
    if max_date is None:
        raise UserNotFound()

    bounds = db.get_user_bounds(user_id)
    if bounds is None:
        raise UserNotFound()

    if base_date is None:
        base_date = max_date
    if base_date > max_date:
        raise BaseDateError("base_date_after_data")
    if base_date < bounds[0]:
        raise BaseDateError("base_date_before_history")

    history = db.get_recent_history(user_id, base_date, HISTORY_DAYS)
    if len(history) < MIN_HISTORY:
        raise InsufficientHistory()

    bundle = _load_bundle()
    series = [item["kwh"] for item in history]
    predictions = []
    for step in range(1, HORIZON + 1):
        target_date = base_date + timedelta(days=step)
        value = _predict_next(bundle, user_id, series, target_date)
        weight = blend_weight(step)
        blended = weight * value + (1.0 - weight) * series[-7]
        series.append(value)
        predictions.append(
            {"date": target_date.isoformat(), "kwh": int(round(max(blended, 1.0)))}
        )

    return {
        "user_id": user_id,
        "base_date": base_date.isoformat(),
        "horizon": HORIZON,
        "model": bundle["model_name"],
        "train_end": bundle["train_end"],
        "history": history,
        "forecast": predictions,
    }
