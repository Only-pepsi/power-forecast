from flask import Blueprint, jsonify, request

from .. import advice_service, db, explain_service, forecast_service
from ..params import date_range, date_value, positive_int, user_id_param
from ..permissions import login_required, resolve_user_scope
from ..responses import (
    db_unavailable,
    failure,
    invalid_user_id,
    user_not_found,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.get("/overview")
def overview():
    try:
        return jsonify(db.get_overview())
    except db.DBError:
        return db_unavailable()


@api_bp.get("/trend")
def trend():
    user_id, error = user_id_param(request.args.get("user_id"))
    if error:
        return error

    granularity = request.args.get("granularity", "day").lower()
    if granularity not in ("day", "month"):
        return failure("invalid_granularity", "granularity 只能是 day 或 month", 400)

    try:
        result = db.get_trend(user_id, granularity)
    except db.DBError:
        return db_unavailable()

    if result is None:
        return user_not_found(user_id, "power_clean")

    return jsonify(result)


@api_bp.get("/forecast")
def forecast():
    user_id, error = user_id_param(request.args.get("user_id"))
    if error:
        return error

    base_date, error = date_value(
        request.args.get("base_date"), "invalid_base_date", "base_date"
    )
    if error:
        return error

    try:
        return jsonify(forecast_service.forecast(user_id, base_date))
    except forecast_service.UserNotFound:
        return user_not_found(user_id, "power_clean")
    except forecast_service.BaseDateError as exc:
        messages = {
            "base_date_before_history": "base_date 早于该企业 clean 数据起点",
            "base_date_after_data": "base_date 晚于数据最新日期",
        }
        return failure(exc.code, messages.get(exc.code, "base_date 不可用"), 400)
    except forecast_service.InsufficientHistory:
        return failure(
            "insufficient_history", "该企业截至 base_date 的历史不足 14 天", 422
        )
    except forecast_service.ModelUnavailable:
        return failure("model_unavailable", "预测模型不可用", 503)
    except db.DBError:
        return db_unavailable()


@api_bp.get("/stats")
def stats():
    user_id, error = user_id_param(request.args.get("user_id"))
    if error:
        return error

    start, end, error = date_range(request.args)
    if error:
        return error

    try:
        result = db.get_stats(user_id, start, end)
    except db.DBError:
        return db_unavailable()

    if result is None:
        return user_not_found(user_id, "power_clean")

    return jsonify(result)


@api_bp.get("/advice")
@login_required
def advice():
    user_id, error = resolve_user_scope(request.args.get("user_id"))
    if error is not None:
        return error

    start, end, error = date_range(request.args)
    if error:
        return error

    try:
        result = advice_service.get_advice(user_id, start, end)
    except db.DBError:
        return db_unavailable()
    if result is None:
        return user_not_found(user_id, "power_clean")
    return jsonify(result)


@api_bp.get("/profile")
def get_profile():
    user_id, error = user_id_param(request.args.get("user_id"))
    if error:
        return error
    try:
        if not db.user_exists(user_id):
            return user_not_found(user_id)
        profile = db.get_profile(user_id)
    except db.DBError:
        return db_unavailable()
    return jsonify(user_id=user_id, alias=profile["alias"], remark=profile["remark"])


@api_bp.put("/profile")
def put_profile():
    payload = request.get_json(silent=True) or {}
    user_id = positive_int(payload.get("user_id"), 0)
    if not user_id:
        return invalid_user_id()

    alias = payload.get("alias")
    remark = payload.get("remark")
    if alias is not None:
        alias = str(alias).strip() or None
        if len(alias) > 100:
            return failure("invalid_alias", "alias 不超过 100 字符", 400)
    if remark is not None:
        remark = str(remark).strip() or None
        if len(remark) > 255:
            return failure("invalid_remark", "remark 不超过 255 字符", 400)

    try:
        if not db.user_exists(user_id):
            return user_not_found(user_id)
        profile = db.upsert_profile(user_id, alias, remark)
    except db.DBError:
        return db_unavailable()
    return jsonify(user_id=user_id, alias=profile["alias"], remark=profile["remark"])


@api_bp.get("/explain")
def explain():
    user_id, error = user_id_param(request.args.get("user_id"))
    if error:
        return error

    base_date, error = date_value(
        request.args.get("base_date"), "invalid_base_date", "base_date"
    )
    if error:
        return error

    try:
        return jsonify(explain_service.explain(user_id, base_date))
    except forecast_service.UserNotFound:
        return user_not_found(user_id, "power_clean")
    except forecast_service.BaseDateError as exc:
        return failure(exc.code, "base_date 不可用", 400)
    except forecast_service.InsufficientHistory:
        return failure(
            "insufficient_history", "该企业截至 base_date 的历史不足 14 天", 422
        )
    except forecast_service.ModelUnavailable:
        return failure("model_unavailable", "预测模型不可用", 503)
    except db.DBError:
        return db_unavailable()
