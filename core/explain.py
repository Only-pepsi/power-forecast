from datetime import timedelta

import pandas as pd
import shap

from .features import make_row

_EXPLAINERS = {}


def _explainer(booster):
    """TreeExplainer 构建约 350ms，按 booster 实例复用。"""
    cached = _EXPLAINERS.get(id(booster))
    if cached is not None and cached[0] is booster:
        return cached[1]
    explainer = shap.TreeExplainer(booster)
    _EXPLAINERS[id(booster)] = (booster, explainer)
    return explainer


def explain_row(bundle, user_id, values, base_date):
    target_date = base_date + timedelta(days=1)
    row = make_row(user_id, values, target_date)
    frame = pd.DataFrame([row], columns=bundle["features"])
    explanation = _explainer(bundle["booster"])(frame)
    shap_values = explanation.values[0]
    base_value = float(explanation.base_values[0])

    items = []
    user_shap = 0.0
    for feature, value, contribution in zip(
        bundle["features"], frame.iloc[0].tolist(), shap_values
    ):
        if feature == "user_id":
            user_shap = float(contribution)
            continue
        items.append(
            {
                "feature": feature,
                "value": float(value),
                "shap": float(contribution),
            }
        )
    items.sort(key=lambda item: abs(item["shap"]), reverse=True)
    prediction = float(bundle["booster"].predict(frame)[0])
    return {
        "user_id": user_id,
        "base_date": base_date.isoformat(),
        "target_date": target_date.isoformat(),
        "model": bundle["model_name"],
        "train_end": bundle["train_end"],
        "base_value": round(base_value + user_shap, 6),
        "prediction_kwh": round(prediction, 6),
        "excluded_feature": "user_id",
        "top_features": [
            {
                "feature": item["feature"],
                "value": round(item["value"], 6),
                "shap": round(item["shap"], 6),
            }
            for item in items[:10]
        ],
    }
