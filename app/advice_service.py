from . import db, explain_service, forecast_service

FEATURE_LABELS = {
    "lag_1": "前一日用电",
    "lag_7": "上周同日用电",
    "lag_14": "两周前同日用电",
    "roll_mean_7": "近 7 日均值",
    "roll_std_7": "近 7 日波动",
    "roll_mean_14": "近 14 日均值",
    "roll_std_14": "近 14 日波动",
    "year": "年份",
    "month": "月份",
    "day": "日期",
    "dow": "星期",
    "is_weekend": "周末",
    "is_month_start": "月初",
    "is_month_end": "月末",
    "quarter": "季度",
}

PEAK_RATIO = 1.5
TROUGH_RATIO = 0.5
CHANGE_WARN_PCT = 20.0
CHANGE_HIGH_PCT = 50.0
DECLINE_DAYS = 3


def _add(advice, code, level, title, message, evidence=None):
    advice.append(
        {
            "code": code,
            "level": level,
            "title": title,
            "message": message,
            "evidence": evidence or {},
        }
    )


def _format_pct(value):
    return ("%+.2f%%" % value) if value is not None else "—"


def build_advice(stats, attribution=None):
    advice = []
    attribution = attribution or {
        "available": False,
        "reason": "归因数据不可用",
    }
    if not stats or stats.get("range", {}).get("n_points", 0) == 0:
        _add(
            advice, "no_data", "info", "区间暂无数据",
            "当前区间没有可用的日用电记录，无法生成建议。",
        )
        return {
            "user_id": stats.get("user_id") if stats else None,
            "range": stats.get("range") if stats else None,
            "metrics": stats.get("metrics") if stats else None,
            "summary": "区间暂无数据，建议先补充日用电记录。",
            "advice": advice,
            "attribution": attribution,
        }

    metrics = stats["metrics"]
    avg_kwh = float(metrics.get("avg_kwh") or 0)
    peak = stats.get("peak")
    trough = stats.get("trough")

    if peak and avg_kwh > 0:
        ratio = peak["kwh"] / avg_kwh
        if ratio >= PEAK_RATIO:
            _add(
                advice, "peak_high", "warn", "峰值偏高",
                "峰值日 %s 用电 %s kWh，为区间均值的 %.2f 倍，建议核查当日生产班次或设备启停。"
                % (peak["date"], peak["kwh"], ratio),
                {"date": peak["date"], "kwh": peak["kwh"],
                 "avg_kwh": avg_kwh, "ratio": round(ratio, 3)},
            )

    if trough and avg_kwh > 0:
        ratio = trough["kwh"] / avg_kwh
        if ratio <= TROUGH_RATIO:
            _add(
                advice, "trough_low", "info", "谷值偏低",
                "谷值日 %s 用电 %s kWh，仅为区间均值的 %.2f 倍，可确认是否存在停产、检修或抄表异常。"
                % (trough["date"], trough["kwh"], ratio),
                {"date": trough["date"], "kwh": trough["kwh"],
                 "avg_kwh": avg_kwh, "ratio": round(ratio, 3)},
            )

    for change in stats.get("changes", []):
        pct = change.get("change_pct")
        if pct is None or abs(pct) < CHANGE_WARN_PCT:
            continue
        level = "high" if abs(pct) >= CHANGE_HIGH_PCT else "warn"
        direction = "上升" if pct > 0 else "下降"
        _add(
            advice,
            "change_%s" % change.get("key", "range"),
            level,
            "环比突变：%s" % change.get("label", "本区间"),
            "%s 电量 %s kWh，较上一等长区间%s %s，建议核对产量、班次或天气变化。"
            % (
                change.get("label", "本区间"),
                change.get("current", {}).get("total_kwh", "—"),
                direction,
                _format_pct(pct),
            ),
            {
                "current": change.get("current"),
                "prev": change.get("prev"),
                "change_kwh": change.get("change_kwh"),
                "change_pct": pct,
            },
        )

    series = stats.get("series", [])
    decline_days = 1
    for index in range(len(series) - 1, 0, -1):
        if series[index]["kwh"] < series[index - 1]["kwh"]:
            decline_days += 1
        else:
            break
    if decline_days >= DECLINE_DAYS:
        first = series[-decline_days]
        last = series[-1]
        drop_pct = (
            (first["kwh"] - last["kwh"]) / first["kwh"] * 100
            if first["kwh"] else None
        )
        _add(
            advice, "consecutive_decline", "warn", "连续下降",
            "最近 %d 个数据点连续下降，%s 的 %s kWh 降至 %s 的 %s kWh（%s）。"
            % (
                decline_days,
                first["date"], first["kwh"],
                last["date"], last["kwh"],
                _format_pct(-drop_pct) if drop_pct is not None else "—",
            ),
            {
                "days": decline_days,
                "from": first,
                "to": last,
                "drop_pct": round(drop_pct, 2) if drop_pct is not None else None,
            },
        )

    top_features = attribution.get("top_features") or []
    if attribution.get("available") and top_features:
        labels = []
        for item in top_features[:3]:
            label = FEATURE_LABELS.get(item["feature"], item["feature"])
            labels.append("%s（贡献 %+.2f）" % (label, item["shap"]))
        _add(
            advice, "attribution_top", "info", "预测归因 Top 特征",
            "下次预测最主要的特征是：%s。可优先从这些因素排查负荷变化。"
            % "、".join(labels),
            {"top_features": top_features[:3],
             "base_date": attribution.get("base_date"),
             "target_date": attribution.get("target_date")},
        )
    elif not attribution.get("available"):
        _add(
            advice, "attribution_unavailable", "info", "归因暂不可用",
            "当前企业历史或模型不足，暂无法生成 SHAP 归因；统计规则仍然有效。",
            {"reason": attribution.get("reason")},
        )

    attention = [item for item in advice if item["level"] in ("warn", "high")]
    if attention:
        summary = "发现 %d 条需要关注的规则信号，建议按提示逐项核查。" % len(attention)
    else:
        summary = "未发现明显异常，建议保持当前用电节奏并持续观察峰谷变化。"

    return {
        "user_id": stats["user_id"],
        "range": stats["range"],
        "metrics": metrics,
        "peak": stats.get("peak"),
        "trough": stats.get("trough"),
        "summary": summary,
        "advice": advice,
        "attribution": attribution,
    }


def _get_attribution(user_id):
    try:
        result = explain_service.explain(user_id)
        top_features = []
        for item in result.get("top_features", [])[:5]:
            enriched = dict(item)
            enriched["label"] = FEATURE_LABELS.get(
                item["feature"], item["feature"]
            )
            top_features.append(enriched)
        return {
            "available": True,
            "base_date": result.get("base_date"),
            "target_date": result.get("target_date"),
            "model": result.get("model"),
            "top_features": top_features,
        }
    except forecast_service.InsufficientHistory:
        return {"available": False, "reason": "该企业历史不足 14 天"}
    except forecast_service.UserNotFound:
        return {"available": False, "reason": "该企业无可用历史数据"}
    except forecast_service.BaseDateError as exc:
        return {"available": False, "reason": exc.code}
    except forecast_service.ModelUnavailable:
        return {"available": False, "reason": "预测模型不可用"}
    except Exception:
        return {"available": False, "reason": "归因暂不可用"}


def get_advice(user_id, start=None, end=None):
    stats = db.get_stats(user_id, start, end)
    if stats is None:
        return None
    return build_advice(stats, _get_attribution(user_id))
