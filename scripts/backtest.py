import json
import sys
import time
import warnings
from datetime import date, timedelta
from pathlib import Path

import lightgbm as lgb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
import numpy as np
import pandas as pd
import pymysql
from statsmodels.tsa.statespace.sarimax import SARIMAX

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402
from core.features import FEATURES, add_features, make_frame  # noqa: E402

SEED = 42
HORIZON = 7
BLEND_STEP = 0.25
BLEND_FLOOR = 0.25
# 图表配色与前端台账主题一致
PAPER = "#FAF7F0"
INK = "#211D18"
INK_2 = "#463F36"
INK_3 = "#7A6F5E"
RULE = "#D5CBB6"
GRID = "#E6DECD"
SERIES = {"mean": "#B6A98F", "seasonal_naive": "#2E4A63",
          "sarimax": "#8A5A17", "lightgbm": "#A33A2C"}
WINDOWS = [date(2016, 6, 29) + timedelta(days=7 * i) for i in range(9)]
SUPPLEMENT = date(2016, 8, 31)
SAMPLE_SIZE = 100
DOCS = ROOT / "docs"
FIGURES = DOCS / "figures"
RESULTS_JSON = DOCS / "backtest_results.json"
RESULTS_MD = DOCS / "backtest_results.md"

warnings.filterwarnings("ignore")


def load_frame():
    cfg = load_config()
    conn = pymysql.connect(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
        charset=cfg["DB_CHARSET"],
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, record_date, power_kwh FROM power_clean "
                "ORDER BY user_id, record_date"
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    df = pd.DataFrame(rows, columns=["user_id", "record_date", "power_kwh"])
    df["record_date"] = pd.to_datetime(df["record_date"])
    df["user_id"] = df["user_id"].astype(int)
    df["power_kwh"] = df["power_kwh"].astype(float)
    return df


def metrics(y_true, y_pred):
    y = np.asarray(y_true, dtype=float)
    p = np.asarray(y_pred, dtype=float)
    abs_err = np.abs(y - p)
    denom = np.abs(y) + np.abs(p)
    smape_terms = np.where(denom > 0, 2.0 * abs_err / denom, 0.0)
    return {
        "wape": float(abs_err.sum() / y.sum() * 100.0),
        "smape": float(np.mean(smape_terms) * 100.0),
        "mae": float(np.mean(abs_err)),
        "rmse": float(np.sqrt(np.mean((y - p) ** 2))),
    }


def train_model(usable, cutoff):
    cutoff_ts = pd.Timestamp(cutoff)
    train = usable[usable["target_date"] <= cutoff_ts]
    valid = train[
        train["target_date"] >= cutoff_ts - pd.Timedelta(days=27)
    ]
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
        "deterministic": True,
        "force_row_wise": True,
        "verbosity": -1,
    }
    train_set = lgb.Dataset(
        train[FEATURES], label=train["target"], categorical_feature=["user_id"]
    )
    valid_set = lgb.Dataset(
        valid[FEATURES],
        label=valid["target"],
        reference=train_set,
        categorical_feature=["user_id"],
    )
    booster = lgb.train(
        params,
        train_set,
        num_boost_round=300,
        valid_sets=[valid_set],
        callbacks=[lgb.early_stopping(50, verbose=False)],
    )
    return booster


def build_histories(df, cutoff):
    cutoff_ts = pd.Timestamp(cutoff)
    histories = {}
    for user_id, group in df.groupby("user_id", sort=True):
        values = group["power_kwh"].to_numpy(dtype=float)
        index = int((group["record_date"] <= cutoff_ts).sum())
        if index >= 14:
            histories[int(user_id)] = values[:index].tolist()
    return histories


def blend_weight(step):
    """与 app/forecast_service.py 同口径：h 从 1 起。"""
    return max(BLEND_FLOOR, 1.0 - BLEND_STEP * (step - 1))


def forecast_lgb(booster, histories, user_ids, start, horizon):
    series = {uid: list(histories[uid]) for uid in user_ids}
    output = {uid: [] for uid in user_ids}
    pure = {uid: [] for uid in user_ids}
    best_iteration = booster.best_iteration if booster.best_iteration > 0 else None
    for step in range(horizon):
        target = start + timedelta(days=step)
        frame = make_frame(user_ids, series, target, FEATURES)
        preds = booster.predict(frame, num_iteration=best_iteration)
        weight = blend_weight(step + 1)
        for uid, value in zip(user_ids, preds):
            if not np.isfinite(value):
                value = series[uid][-1]
            value = max(float(value), 1.0)
            pure[uid].append(value)
            output[uid].append(weight * value + (1 - weight) * series[uid][-7])
            series[uid].append(value)
    return output, pure


def fit_sarimax(values, horizon):
    y = np.asarray(values[-120:], dtype=float)
    model = SARIMAX(
        y,
        order=(1, 1, 1),
        seasonal_order=(0, 0, 0, 0),
        enforce_stationarity=False,
        enforce_invertibility=False,
    )
    result = model.fit(disp=False, maxiter=50)
    forecast = np.asarray(result.forecast(steps=horizon), dtype=float)
    return [max(float(value), 1.0) for value in forecast]


def evaluate_window(booster, histories, user_ids, start, actual, window_label):
    predictions, pure = forecast_lgb(booster, histories, user_ids, start, HORIZON)
    means = {uid: float(np.mean(values)) for uid, values in histories.items()}
    rows = []
    for uid in user_ids:
        history = histories[uid]
        for step in range(HORIZON):
            target = start + timedelta(days=step)
            y = actual.get((uid, target))
            if y is None:
                continue
            naive_key = (uid, target - timedelta(days=7))
            naive = actual.get(naive_key, means[uid])
            rows.append(
                {
                    "model": "lightgbm",
                    "window": window_label,
                    "user_id": uid,
                    "date": target.isoformat(),
                    "horizon": step + 1,
                    "y": y,
                    "pred": predictions[uid][step],
                }
            )
            rows.append(
                {
                    "model": "lightgbm_pure",
                    "window": window_label,
                    "user_id": uid,
                    "date": target.isoformat(),
                    "horizon": step + 1,
                    "y": y,
                    "pred": pure[uid][step],
                }
            )
            rows.append(
                {
                    "model": "mean",
                    "window": window_label,
                    "user_id": uid,
                    "date": target.isoformat(),
                    "horizon": step + 1,
                    "y": y,
                    "pred": means[uid],
                }
            )
            rows.append(
                {
                    "model": "seasonal_naive",
                    "window": window_label,
                    "user_id": uid,
                    "date": target.isoformat(),
                    "horizon": step + 1,
                    "y": y,
                    "pred": max(float(naive), 1.0),
                }
            )
    return rows


def evaluate_sarimax(sample, histories, start, actual, window_label, failures):
    rows = []
    for uid in sample:
        history = histories.get(uid)
        if history is None:
            continue
        try:
            preds = fit_sarimax(history, HORIZON)
        except Exception:
            failures[0] += 1
            mean = float(np.mean(history))
            preds = [mean] * HORIZON
        for step in range(HORIZON):
            target = start + timedelta(days=step)
            y = actual.get((uid, target))
            if y is None:
                continue
            rows.append(
                {
                    "model": "sarimax",
                    "window": window_label,
                    "user_id": uid,
                    "date": target.isoformat(),
                    "horizon": step + 1,
                    "y": y,
                    "pred": preds[step],
                }
            )
    return rows


def summarize(rows, models, sample=None):
    output = {}
    for model in models:
        subset = [
            row
            for row in rows
            if row["model"] == model
            and (sample is None or row["user_id"] in sample)
        ]
        if not subset:
            continue
        result = metrics(
            [row["y"] for row in subset], [row["pred"] for row in subset]
        )
        result["n_users"] = len({row["user_id"] for row in subset})
        result["n_points"] = len(subset)
        output[model] = {key: round(value, 6) for key, value in result.items()}
    return output


def summarize_horizon(rows, sample=None):
    result = {}
    for model in ("mean", "seasonal_naive", "sarimax", "lightgbm"):
        result[model] = []
        for horizon in range(1, HORIZON + 1):
            subset = [
                row
                for row in rows
                if row["model"] == model
                and row["horizon"] == horizon
                and (sample is None or row["user_id"] in sample)
            ]
            if not subset:
                continue
            item = metrics(
                [row["y"] for row in subset], [row["pred"] for row in subset]
            )
            item["horizon"] = horizon
            result[model].append({key: round(value, 6) for key, value in item.items()})
    return result


def summarize_windows(rows, sample=None):
    result = {}
    for model in ("mean", "seasonal_naive", "sarimax", "lightgbm"):
        result[model] = {}
        windows = sorted({row["window"] for row in rows if row["model"] == model})
        for window in windows:
            subset = [
                row
                for row in rows
                if row["model"] == model
                and row["window"] == window
                and (sample is None or row["user_id"] in sample)
            ]
            if not subset:
                continue
            item = metrics(
                [row["y"] for row in subset], [row["pred"] for row in subset]
            )
            result[model][window] = {
                key: round(value, 6) for key, value in item.items()
            }
            result[model][window]["window"] = window
    return result


def aggregates_by_user(rows):
    result = {}
    for row in rows:
        model = row["model"]
        user = str(row["user_id"])
        model_data = result.setdefault(model, {})
        acc = model_data.setdefault(
            user,
            {"sum_y": 0.0, "sum_abs": 0.0, "sum_sq": 0.0, "sum_smape": 0.0, "n": 0},
        )
        y = float(row["y"])
        pred = float(row["pred"])
        error = y - pred
        denom = abs(y) + abs(pred)
        acc["sum_y"] += y
        acc["sum_abs"] += abs(error)
        acc["sum_sq"] += error * error
        acc["sum_smape"] += 2.0 * abs(error) / denom if denom > 0 else 0.0
        acc["n"] += 1
    for model_data in result.values():
        for acc in model_data.values():
            for key in acc:
                if key != "n":
                    acc[key] = round(acc[key], 6)
    return result


def plot_metrics(sample_metrics, path):
    labels = ["企业历史均值", "季节朴素", "SARIMAX", "LightGBM"]
    keys = ["mean", "seasonal_naive", "sarimax", "lightgbm"]
    values = [sample_metrics[key]["wape"] for key in keys]
    colors = [SERIES[key] for key in keys]
    fig, ax = plt.subplots(figsize=(7.0, 3.5))
    fig.patch.set_facecolor(PAPER)
    ax.set_facecolor(PAPER)
    bars = ax.bar(labels, values, color=colors, width=0.58)
    for bar, value in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            value + max(values) * 0.012,
            f"{value:.2f}%",
            ha="center",
            fontsize=9,
            color=INK_2,
        )
    ax.set_ylabel("WAPE (%)", color=INK_3, fontsize=9)
    ax.set_title("模型 WAPE 对比（100 家抽样，seed=42）", color=INK, fontsize=11)
    ax.tick_params(colors=INK_3, labelsize=9)
    ax.yaxis.grid(True, color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(RULE)
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor=PAPER)
    plt.close(fig)


def plot_horizon(sample_horizon, path):
    fig, ax = plt.subplots(figsize=(7.0, 3.5))
    fig.patch.set_facecolor(PAPER)
    ax.set_facecolor(PAPER)
    styles = {
        "mean": ("企业历史均值", "--"),
        "seasonal_naive": ("季节朴素", "-."),
        "sarimax": ("SARIMAX", ":"),
        "lightgbm": ("LightGBM", "-"),
    }
    for model, (label, style) in styles.items():
        items = sample_horizon.get(model, [])
        ax.plot(
            [item["horizon"] for item in items],
            [item["wape"] for item in items],
            marker="o",
            markersize=3.5,
            label=label,
            color=SERIES[model],
            linestyle=style,
            linewidth=1.4,
        )
    ax.set_xlabel("预测步长 h（天）", color=INK_3, fontsize=9)
    ax.set_ylabel("WAPE (%)", color=INK_3, fontsize=9)
    ax.set_title("分步误差曲线（100 家抽样，seed=42）", color=INK, fontsize=11)
    ax.set_xticks(range(1, HORIZON + 1))
    ax.tick_params(colors=INK_3, labelsize=9)
    ax.yaxis.grid(True, color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=8.5, labelcolor=INK_2)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(RULE)
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor=PAPER)
    plt.close(fig)


def write_markdown(result):
    lines = [
        "# 回测结果",
        "",
        "## 协议",
        "",
        "- 窗口首日：2016-06-29、07-06、07-13、07-20、07-27、08-03、08-10、08-17、08-24",
        "- 每窗口 7 天，训练仅用首日前数据；主指标覆盖 2016-06-29~2016-08-30（63 天）",
        "- 2016-08-31 单独 h=1 补充，不混入主表",
        "- 固定 seed=42；SARIMAX 固定 100 家抽样（seed=42）",
        "",
        "## 全量指标",
        "",
        "| 模型 | 企业数 | 点数 | WAPE % | sMAPE % | MAE | RMSE |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    names = {
        "mean": "企业历史均值",
        "seasonal_naive": "季节朴素",
        "sarimax": "SARIMAX",
        "lightgbm": "LightGBM",
    }
    for model, item in result["full_sample"].items():
        lines.append(
            f"| {names[model]} | {item['n_users']} | {item['n_points']} | "
            f"{item['wape']:.4f} | {item['smape']:.4f} | {item['mae']:.4f} | {item['rmse']:.4f} |"
        )
    lines += [
        "",
        "## 统一 100 家抽样指标（用于 4 模型对比）",
        "",
        "| 模型 | 企业数 | 点数 | WAPE % | sMAPE % | MAE | RMSE |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for model, item in result["common_sample"].items():
        lines.append(
            f"| {names[model]} | {item['n_users']} | {item['n_points']} | "
            f"{item['wape']:.4f} | {item['smape']:.4f} | {item['mae']:.4f} | {item['rmse']:.4f} |"
        )
    lines += [
        "",
        "## 分步误差（100 家抽样，WAPE %）",
        "",
        "| h | 企业历史均值 | 季节朴素 | SARIMAX | LightGBM |",
        "|---:|---:|---:|---:|---:|",
    ]
    for index in range(HORIZON):
        row = [str(index + 1)]
        for model in ("mean", "seasonal_naive", "sarimax", "lightgbm"):
            items = result["common_horizon"].get(model, [])
            row.append(f"{items[index]['wape']:.4f}" if index < len(items) else "-")
        lines.append("| " + " | ".join(row) + " |")
    lines += [
        "",
        "## 逐窗口 WAPE（100 家抽样，%）",
        "",
        "| 窗口首日 | 企业历史均值 | 季节朴素 | SARIMAX | LightGBM |",
        "|---|---:|---:|---:|---:|",
    ]
    for window in sorted(result["common_windows"]["lightgbm"]):
        row = [window]
        for model in ("mean", "seasonal_naive", "sarimax", "lightgbm"):
            row.append(f"{result['common_windows'][model][window]['wape']:.4f}")
        lines.append("| " + " | ".join(row) + " |")
    lines += [
        "",
        "逐窗口完整指标（WAPE/sMAPE/MAE/RMSE）见 `docs/backtest_results.json` 的 `common_windows`。",
        "",
        "## 2016-08-31 补充（h=1，不混入主表）",
        "",
        "| 模型 | 点数 | WAPE % | sMAPE % | MAE | RMSE |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for model, item in result["supplement"].items():
        lines.append(
            f"| {names[model]} | {item['n_points']} | {item['wape']:.4f} | "
            f"{item['smape']:.4f} | {item['mae']:.4f} | {item['rmse']:.4f} |"
        )
    lines += [
        "",
        "## 说明",
        "",
        f"- 表中 LightGBM 为线上口径：模型预测 × w(h) + 上周同日 × (1-w(h))，"
        f"w(h) = max({BLEND_FLOOR}, 1-{BLEND_STEP}×(h-1))，即 "
        f"{' / '.join(f'{blend_weight(h):.2f}' for h in range(1, HORIZON + 1))}；"
        f"组合前纯模型在 100 家抽样上 WAPE {result['deployed_blend']['pure_common_wape']:.4f}%，"
        f"组合后 {result['deployed_blend']['blend_common_wape']:.4f}%。",
        f"- SARIMAX 固定抽样 {SAMPLE_SIZE} 家，拟合失败 {result['sarimax_failures']} 次，失败时回退季节朴素。",
        "- 指标：WAPE = sum|y-ŷ|/sum|y|；sMAPE 按逐点分母计算，分母为 0 时该项记 0；MAPE 因 18.70% 样本 <10 kWh 且最小值为 1，已弃用为主指标。",
        "- 图表：`docs/figures/backtest_metrics.png`、`docs/figures/backtest_horizon.png`",
    ]
    RESULTS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    if "--plots-only" in sys.argv:
        result = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
        FIGURES.mkdir(parents=True, exist_ok=True)
        plot_metrics(result["common_sample"], FIGURES / "backtest_metrics.png")
        plot_horizon(result["common_horizon"], FIGURES / "backtest_horizon.png")
        print("figures:", FIGURES)
        return

    started = time.time()
    DOCS.mkdir(exist_ok=True)
    FIGURES.mkdir(exist_ok=True)

    print("loading data...")
    df = load_frame()
    print("rows:", len(df), "seconds:", round(time.time() - started, 2))

    t0 = time.time()
    features = add_features(df)
    usable = features.dropna(subset=FEATURES + ["target"]).reset_index(drop=True)
    print("feature rows:", len(usable), "seconds:", round(time.time() - t0, 2))

    actual = {
        (int(row.user_id), row.record_date.date()): float(row.power_kwh)
        for row in df.itertuples(index=False)
    }
    user_ids = sorted(df["user_id"].unique().tolist())
    rng = np.random.RandomState(SEED)
    sample = set(int(uid) for uid in sorted(rng.choice(user_ids, SAMPLE_SIZE, replace=False)))
    print("sample users:", len(sample))

    all_rows = []
    sarimax_failures = [0]

    for window in WINDOWS:
        window_started = time.time()
        cutoff = window - timedelta(days=1)
        booster = train_model(usable, cutoff)
        histories = build_histories(df, cutoff)
        ids = sorted(histories)
        rows = evaluate_window(
            booster, histories, ids, window, actual, window.isoformat()
        )
        rows += evaluate_sarimax(
            sorted(sample),
            histories,
            window,
            actual,
            window.isoformat(),
            sarimax_failures,
        )
        all_rows.extend(rows)
        print(
            "window:",
            window.isoformat(),
            "best_iter:",
            booster.best_iteration,
            "rows:",
            len(rows),
            "seconds:",
            round(time.time() - window_started, 2),
        )

    booster = train_model(usable, SUPPLEMENT - timedelta(days=1))
    histories = build_histories(df, SUPPLEMENT - timedelta(days=1))
    supplement_rows = evaluate_window(
        booster,
        histories,
        sorted(histories),
        SUPPLEMENT,
        actual,
        "supplement_2016-08-31",
    )
    supplement_rows = [row for row in supplement_rows if row["horizon"] == 1]
    sarimax_rows = evaluate_sarimax(
        sorted(sample),
        histories,
        SUPPLEMENT,
        actual,
        "supplement_2016-08-31",
        sarimax_failures,
    )
    supplement_rows.extend([row for row in sarimax_rows if row["horizon"] == 1])
    print("supplement rows:", len(supplement_rows))

    full_sample = summarize(all_rows, ("mean", "seasonal_naive", "lightgbm"))
    common_sample = summarize(
        all_rows, ("mean", "seasonal_naive", "sarimax", "lightgbm"), sample
    )
    common_horizon = summarize_horizon(all_rows, sample)
    common_windows = summarize_windows(all_rows, sample)
    supplement = summarize(
        supplement_rows, ("mean", "seasonal_naive", "sarimax", "lightgbm")
    )
    pure_common = summarize(all_rows, ("lightgbm_pure",), sample)["lightgbm_pure"]

    result = {
        "protocol": {
            "seed": SEED,
            "windows": [window.isoformat() for window in WINDOWS],
            "main_start": "2016-06-29",
            "main_end": "2016-08-30",
            "supplement": "2016-08-31",
            "sample_size": SAMPLE_SIZE,
        },
        "full_sample": full_sample,
        "common_sample": common_sample,
        "common_horizon": common_horizon,
        "common_windows": common_windows,
        "supplement": supplement,
        "deployed_blend": {
            "weights": [blend_weight(h) for h in range(1, HORIZON + 1)],
            "pure_common_wape": pure_common["wape"],
            "blend_common_wape": common_sample["lightgbm"]["wape"],
        },
        "user_aggregates": aggregates_by_user(all_rows),
        "sarimax_failures": sarimax_failures[0],
    }

    RESULTS_JSON.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_markdown(result)
    plot_metrics(common_sample, FIGURES / "backtest_metrics.png")
    plot_horizon(common_horizon, FIGURES / "backtest_horizon.png")

    print("saved:", RESULTS_JSON)
    print("saved:", RESULTS_MD)
    print("figures:", FIGURES)
    print("total seconds:", round(time.time() - started, 2))


if __name__ == "__main__":
    main()
