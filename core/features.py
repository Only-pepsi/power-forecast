"""特征工程唯一实现：训练、回测、线上推理都从这里取。

- `add_features(df)`：批量构表（训练/回测）。
- `make_row(user_id, values, target_date)`：单条推理，必须与批量版同口径。
- `make_frame(...)`：把多条单条特征拼成预测入参 DataFrame。

改这里等于同时改训练、回测和线上；三处不得再各写一份。
"""
import statistics
from datetime import timedelta

import pandas as pd

FEATURES = [
    "user_id",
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
]


def calendar_features(target_date):
    return {
        "year": target_date.year,
        "month": target_date.month,
        "day": target_date.day,
        "dow": target_date.weekday(),
        "is_weekend": int(target_date.weekday() >= 5),
        "is_month_start": int(target_date.day == 1),
        "is_month_end": int((target_date + timedelta(days=1)).month != target_date.month),
        "quarter": (target_date.month - 1) // 3 + 1,
    }


def add_features(df):
    df = df.sort_values(["user_id", "record_date"]).reset_index(drop=True)
    grouped = df.groupby("user_id")["power_kwh"]

    df["lag_1"] = grouped.shift(1)
    df["lag_7"] = grouped.shift(7)
    df["lag_14"] = grouped.shift(14)
    for window in (7, 14):
        df[f"roll_mean_{window}"] = df.groupby("user_id")["power_kwh"].transform(
            lambda s, w=window: s.shift(1).rolling(w).mean()
        )
        df[f"roll_std_{window}"] = df.groupby("user_id")["power_kwh"].transform(
            lambda s, w=window: s.shift(1).rolling(w).std()
        )

    df["target_date"] = df["record_date"] + pd.Timedelta(days=1)
    target_dt = df["target_date"].dt
    df["year"] = target_dt.year
    df["month"] = target_dt.month
    df["day"] = target_dt.day
    df["dow"] = target_dt.dayofweek
    df["is_weekend"] = (target_dt.dayofweek >= 5).astype(int)
    df["is_month_start"] = (target_dt.day == 1).astype(int)
    df["is_month_end"] = target_dt.is_month_end.astype(int)
    df["quarter"] = target_dt.quarter
    df["target"] = grouped.shift(-1)
    return df


def make_row(user_id, values, target_date):
    """单条推理特征。std 用样本标准差（ddof=1），与 pandas rolling.std() 一致。"""
    recent = values[-14:]
    row = {
        "user_id": user_id,
        "lag_1": values[-1],
        "lag_7": values[-7],
        "lag_14": values[-14],
        "roll_mean_7": statistics.mean(values[-7:]),
        "roll_std_7": statistics.stdev(values[-7:]),
        "roll_mean_14": statistics.mean(recent),
        "roll_std_14": statistics.stdev(recent),
    }
    row.update(calendar_features(target_date))
    return row


def make_frame(user_ids, series, target_date, features=FEATURES):
    """多条推理的预测入参；`series` 为 {user_id: 历史值列表}。"""
    return pd.DataFrame(
        [make_row(uid, series[uid], target_date) for uid in user_ids],
        columns=features,
    )
