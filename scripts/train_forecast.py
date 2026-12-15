# -*- coding: utf-8 -*-
"""训练 7 天递归预测用的单步 LightGBM 模型。

训练截止 2016-05-31，验证 2016-06-01~2016-06-28，种子 42。
输出 models/ 下的模型文件与训练元数据 JSON。
"""
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import pymysql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.features import FEATURES, add_features  # noqa: E402

MODELS_DIR = ROOT / "models"
TRAIN_END = pd.Timestamp("2016-05-31")
VALID_START = pd.Timestamp("2016-06-01")
VALID_END = pd.Timestamp("2016-06-28")
SEED = 42
HORIZON = 7


def load_db_config():
    cfg = {}
    env_file = ROOT / ".env"
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            cfg[key.strip()] = value.strip()
    for key in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_CHARSET"):
        if os.environ.get(key):
            cfg[key] = os.environ[key]
    return cfg


def load_frame(cfg):
    conn = pymysql.connect(
        host=cfg["DB_HOST"],
        port=int(cfg["DB_PORT"]),
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
        charset=cfg["DB_CHARSET"],
    )
    try:
        df = pd.read_sql(
            "SELECT user_id, record_date, power_kwh FROM power_clean "
            "ORDER BY user_id, record_date",
            conn,
        )
    finally:
        conn.close()
    df["record_date"] = pd.to_datetime(df["record_date"])
    return df


def metrics(y_true, y_pred):
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    mae = float(np.mean(np.abs(y_true - y_pred)))
    rmse = float(np.sqrt(np.mean((y_true - y_pred) ** 2)))
    mape = float(np.mean(np.abs((y_true - y_pred) / y_true)) * 100)
    return {"mae": round(mae, 4), "rmse": round(rmse, 4), "mape": round(mape, 4)}


def main():
    started = time.time()
    cfg = load_db_config()
    df = load_frame(cfg)
    print("loaded rows:", len(df), "seconds:", round(time.time() - started, 2))

    t0 = time.time()
    df = add_features(df)
    usable = df.dropna(subset=FEATURES + ["target", "target_date"])
    train = usable[usable["target_date"] <= TRAIN_END]
    valid = usable[
        (usable["target_date"] >= VALID_START) & (usable["target_date"] <= VALID_END)
    ]
    print("feature seconds:", round(time.time() - t0, 2))
    print("train rows:", len(train), "enterprises:", train["user_id"].nunique())
    print("valid rows:", len(valid), "enterprises:", valid["user_id"].nunique())

    X_train, y_train = train[FEATURES], train["target"]
    X_valid, y_valid = valid[FEATURES], valid["target"]

    naive_pred = valid["lag_7"].to_numpy()
    naive_metrics = metrics(y_valid, naive_pred)
    print("seasonal_naive:", json.dumps(naive_metrics, ensure_ascii=False))

    params = {
        "objective": "regression",
        "metric": "mae",
        "learning_rate": 0.05,
        "num_leaves": 63,
        "min_data_in_leaf": 50,
        "feature_fraction": 0.8,
        "bagging_fraction": 0.8,
        "bagging_freq": 1,
        "seed": SEED,
        "num_threads": -1,
        "verbosity": -1,
    }
    train_set = lgb.Dataset(
        X_train, label=y_train, categorical_feature=["user_id"], free_raw_data=False
    )
    valid_set = lgb.Dataset(
        X_valid,
        label=y_valid,
        reference=train_set,
        categorical_feature=["user_id"],
        free_raw_data=False,
    )

    t1 = time.time()
    booster = lgb.train(
        params,
        train_set,
        num_boost_round=2000,
        valid_sets=[valid_set],
        callbacks=[lgb.early_stopping(50, verbose=False), lgb.log_evaluation(0)],
    )
    train_seconds = round(time.time() - t1, 2)
    print("train seconds:", train_seconds, "best_iteration:", booster.best_iteration)

    pred = booster.predict(X_valid, num_iteration=booster.best_iteration)
    model_metrics = metrics(y_valid, pred)
    print("lightgbm:", json.dumps(model_metrics, ensure_ascii=False))

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    stem = "forecast_lightgbm_train_2016-05-31_seed42"
    model_path = MODELS_DIR / f"{stem}.joblib"
    meta_path = MODELS_DIR / f"{stem}.json"

    joblib.dump(
        {
            "booster": booster,
            "features": FEATURES,
            "model_name": "lightgbm",
            "train_end": "2016-05-31",
            "horizon": HORIZON,
            "seed": SEED,
        },
        model_path,
    )

    metadata = {
        "model_name": "lightgbm",
        "model_file": model_path.name,
        "train_end": "2016-05-31",
        "validation_start": "2016-06-01",
        "validation_end": "2016-06-28",
        "seed": SEED,
        "horizon": HORIZON,
        "rows_train": int(len(train)),
        "rows_valid": int(len(valid)),
        "enterprises_train": int(train["user_id"].nunique()),
        "features": FEATURES,
        "best_iteration": int(booster.best_iteration),
        "lightgbm_version": lgb.__version__,
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "metrics": {
            "seasonal_naive": naive_metrics,
            "lightgbm": model_metrics,
        },
    }
    meta_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("saved:", model_path)
    print("saved:", meta_path)
    print("total seconds:", round(time.time() - started, 2))


if __name__ == "__main__":
    main()
