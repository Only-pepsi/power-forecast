import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pymysql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402

RESULTS = ROOT / "docs" / "backtest_results.json"
OUTPUT_MD = ROOT / "docs" / "segment_wape.md"
OUTPUT_PNG = ROOT / "docs" / "figures" / "segment_wape.png"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

SEGMENTS = [
    ("<100", 0.0, 100.0),
    ("100-1000", 100.0, 1000.0),
    (">1000", 1000.0, float("inf")),
]
MODELS = [
    ("seasonal_naive", "季节朴素"),
    ("sarimax", "SARIMAX"),
    ("lightgbm", "LightGBM"),
]


def load_means():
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
                "SELECT user_id, AVG(power_kwh) FROM power_clean GROUP BY user_id"
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return {int(user_id): float(mean) for user_id, mean in rows}


def segment_of(value):
    for label, low, high in SEGMENTS:
        if low <= value < high:
            return label
    return ">1000"


def summarize(data, means):
    result = {}
    for model, _ in MODELS:
        result[model] = {}
        for label, _, _ in SEGMENTS:
            result[model][label] = {
                "users": 0,
                "n": 0,
                "sum_y": 0.0,
                "sum_abs": 0.0,
                "sum_sq": 0.0,
                "sum_smape": 0.0,
            }

    for model, _ in MODELS:
        for user, acc in data["user_aggregates"].get(model, {}).items():
            bucket = result[model][segment_of(means[int(user)])]
            bucket["users"] += 1
            for key in ("n", "sum_y", "sum_abs", "sum_sq", "sum_smape"):
                bucket[key] += acc[key]

    output = {}
    for model, _ in MODELS:
        output[model] = {}
        for label, _, _ in SEGMENTS:
            item = result[model][label]
            n = item["n"]
            output[model][label] = {
                "users": item["users"],
                "n": n,
                "wape": item["sum_abs"] / item["sum_y"] * 100.0 if item["sum_y"] else 0.0,
                "smape": item["sum_smape"] / n * 100.0 if n else 0.0,
                "mae": item["sum_abs"] / n if n else 0.0,
                "rmse": (item["sum_sq"] / n) ** 0.5 if n else 0.0,
            }
    return output


def plot(metrics):
    labels = [label for label, _, _ in SEGMENTS]
    paper, ink, ink_2, ink_3, rule, grid = (
        "#FAF7F0", "#211D18", "#463F36", "#7A6F5E", "#D5CBB6", "#E6DECD",
    )
    colors = {"seasonal_naive": "#2E4A63", "sarimax": "#8A5A17", "lightgbm": "#A33A2C"}
    fig, axes = plt.subplots(1, 2, figsize=(10.6, 3.8))
    fig.patch.set_facecolor(paper)
    width = 0.26
    x = list(range(len(labels)))

    for ax, metric, title in (
        (axes[0], "wape", "分档 WAPE (%)"),
        (axes[1], "smape", "分档 sMAPE (%)"),
    ):
        ax.set_facecolor(paper)
        for index, (model, name) in enumerate(MODELS):
            values = [metrics[model][label][metric] for label in labels]
            positions = [item + (index - 1) * width for item in x]
            bars = ax.bar(positions, values, width, label=name, color=colors[model])
            for bar, value in zip(bars, values):
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    value + max(1.0, max(values) * 0.012),
                    f"{value:.1f}",
                    ha="center",
                    fontsize=7,
                    color=ink_2,
                )
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_xlabel("企业日均用电量分档（kWh/日）", color=ink_3, fontsize=9)
        ax.set_title(title, color=ink, fontsize=11)
        ax.tick_params(colors=ink_3, labelsize=9)
        ax.yaxis.grid(True, color=grid, linewidth=0.7)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(rule)
        ax.spines["bottom"].set_color(rule)

    axes[1].legend(frameon=False, fontsize=8.5, labelcolor=ink_2)
    fig.suptitle("分档误差：季节朴素 / SARIMAX(100家) / LightGBM", color=ink, fontsize=11)
    fig.tight_layout()
    fig.savefig(OUTPUT_PNG, dpi=150, facecolor=paper)
    plt.close(fig)


def write_markdown(metrics):
    lines = [
        "# 分档 WAPE",
        "",
        "## 口径",
        "",
        "- 分档依据：`power_clean` 中每家企业的日均用电量（全历史 AVG）。",
        "- 分档：`<100`、`100-1000`（含 1000）、`>1000` kWh/日。",
        "- 预测误差复用回测主区间 2016-06-29~2016-08-30 的逐企业汇总，不重新训练。",
        "- SARIMAX 仅覆盖固定 100 家抽样（seed=42）；其余模型覆盖 1,454 家。",
        "",
        "## 结果",
        "",
        "| 分档 | 模型 | 企业数 | 点数 | WAPE % | sMAPE % | MAE | RMSE |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, _, _ in SEGMENTS:
        for model, name in MODELS:
            item = metrics[model][label]
            lines.append(
                f"| {label} | {name} | {item['users']} | {item['n']} | "
                f"{item['wape']:.4f} | {item['smape']:.4f} | "
                f"{item['mae']:.4f} | {item['rmse']:.4f} |"
            )
    total_users = sum(metrics["lightgbm"][label]["users"] for label, _, _ in SEGMENTS)
    small = metrics["lightgbm"]["<100"]
    small_naive = metrics["seasonal_naive"]["<100"]
    mid = metrics["lightgbm"]["100-1000"]
    mid_naive = metrics["seasonal_naive"]["100-1000"]
    large = metrics["lightgbm"][">1000"]
    large_naive = metrics["seasonal_naive"][">1000"]
    lines += [
        "",
        "## 解读",
        "",
        f"- `<100` 档 {small['users']} 家，占全量 {small['users']/total_users*100:.2f}%；"
        f"LightGBM WAPE {small['wape']:.2f}%、sMAPE {small['smape']:.2f}%，"
        f"同档季节朴素为 {small_naive['wape']:.2f}% / {small_naive['smape']:.2f}%。",
        f"- `100-1000` 档 LightGBM WAPE {mid['wape']:.2f}% 低于季节朴素 {mid_naive['wape']:.2f}%；"
        f"`>1000` 档为 {large['wape']:.2f}% 对 {large_naive['wape']:.2f}%。",
        f"- 全量 sMAPE 更差主要由 `<100` 档小值企业驱动；"
        f"全量 RMSE 略低则受 `>1000` 档大用户绝对误差影响"
        f"（{large['rmse']:.2f} 对 {large_naive['rmse']:.2f}）。",
    ]
    lines += [
        "",
        "## 图表",
        "",
        "- `docs/figures/segment_wape.png`",
        "",
        "## 说明",
        "",
        "- 分档只用于误差归因，不参与训练或调参。",
        "- SARIMAX 的企业数与点数只统计 100 家抽样，不能与全量直接比较。",
    ]
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    if "user_aggregates" not in data:
        raise SystemExit("backtest_results.json 缺少 user_aggregates，请先重跑 backtest.py")
    means = load_means()
    metrics = summarize(data, means)
    OUTPUT_MD.parent.mkdir(exist_ok=True)
    OUTPUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    write_markdown(metrics)
    plot(metrics)
    print("saved:", OUTPUT_MD)
    print("saved:", OUTPUT_PNG)
    for model, _ in MODELS:
        print(model, {label: round(metrics[model][label]["wape"], 2) for label, _, _ in SEGMENTS})


if __name__ == "__main__":
    main()
