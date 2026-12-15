from datetime import datetime

from flask import Blueprint, abort, jsonify, render_template, request, session

from .. import db, import_service, profile_service
from ..params import positive_int
from ..permissions import admin_required
from ..responses import (
    batch_not_found,
    db_unavailable,
    failure,
    invalid_user_id,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_api_bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")

ACCOUNT_ROLES = ("admin", "enterprise", "user")
ACCOUNT_STATUSES = ("active", "disabled")
AUDIT_ACTIONS = ("insert", "update", "delete")
AUDIT_SOURCES = ("import", "manual")


@admin_bp.get("/enterprises")
@admin_required
def enterprises():
    return render_template("admin_enterprises.html")


@admin_bp.get("/enterprises/<int:user_id>")
@admin_required
def enterprise_edit(user_id):
    try:
        exists = db.user_exists(user_id)
    except db.DBError:
        abort(503)
    if not exists:
        abort(404)
    return render_template(
        "profile.html", profile_user_id=user_id, profile_mode="admin"
    )


@admin_bp.get("/users")
@admin_required
def users():
    return render_template("admin_users.html")


@admin_bp.get("/imports")
@admin_required
def imports():
    return render_template("admin_imports.html")


@admin_bp.get("/audit")
@admin_required
def audit():
    return render_template("admin_audit.html")


@admin_api_bp.get("/enterprises")
@admin_required
def api_enterprises():
    keyword = request.args.get("keyword", "").strip()
    page = positive_int(request.args.get("page"), 1)
    page_size = positive_int(request.args.get("page_size"), 20, 100)
    try:
        result = db.list_enterprises(keyword, page, page_size)
    except db.DBError:
        return db_unavailable()
    for item in result["items"]:
        item["completeness"] = profile_service.completeness(item)
    result["keyword"] = keyword
    return jsonify(result)


@admin_api_bp.get("/imports")
@admin_required
def api_imports():
    raw_user_id = request.args.get("user_id", "").strip()
    user_id = positive_int(raw_user_id, 0) if raw_user_id else None
    if raw_user_id and not user_id:
        return invalid_user_id()
    status = request.args.get("status", "").strip()
    page = positive_int(request.args.get("page"), 1)
    page_size = positive_int(request.args.get("page_size"), 20, 100)
    try:
        result = db.list_import_batches(user_id, status or None, page, page_size)
    except db.DBError:
        return db_unavailable()
    result["status"] = status
    return jsonify(result)


@admin_api_bp.get("/imports/<int:batch_id>")
@admin_required
def api_import_detail(batch_id):
    try:
        detail = import_service.batch_detail(batch_id)
    except db.DBError:
        return db_unavailable()
    if detail is None:
        return batch_not_found()
    return jsonify(detail)


@admin_api_bp.get("/users")
@admin_required
def api_users():
    keyword = (request.args.get("keyword") or "").strip()
    role = (request.args.get("role") or "").strip()
    status = (request.args.get("status") or "").strip()
    if role and role not in ACCOUNT_ROLES:
        return failure("invalid_role", "角色参数不合法", 400)
    if status and status not in ACCOUNT_STATUSES:
        return failure("invalid_status", "状态参数不合法", 400)
    page = positive_int(request.args.get("page"), 1)
    page_size = positive_int(request.args.get("page_size"), 20, 100)
    try:
        result = db.list_accounts(keyword, role, status, page, page_size)
    except db.DBError:
        return db_unavailable()
    result["filters"] = {"keyword": keyword, "role": role, "status": status}
    return jsonify(result)


@admin_api_bp.put("/users/<int:account_id>/status")
@admin_required
def api_user_status(account_id):
    payload = request.get_json(silent=True) or {}
    status = (payload.get("status") or "").strip()
    if status not in ACCOUNT_STATUSES:
        return failure("invalid_status", "状态必须为 active 或 disabled", 400)
    try:
        result = db.set_account_status(account_id, status, session.get("user_id"))
    except db.AccountNotFound:
        return failure("account_not_found", "账号不存在", 404)
    except db.AccountProtected as exc:
        messages = {
            "cannot_disable_self": "不能禁用当前登录账号",
            "last_admin": "至少保留一个启用状态的管理员",
        }
        return failure(exc.code, messages.get(exc.code, "账号状态变更被拒绝"), 409)
    except db.DBError:
        return db_unavailable()
    return jsonify(result)


@admin_api_bp.get("/audit")
@admin_required
def api_audit():
    raw_user_id = (request.args.get("user_id") or "").strip()
    user_id = positive_int(raw_user_id, 0) if raw_user_id else None
    if raw_user_id and not user_id:
        return invalid_user_id()
    action = (request.args.get("action") or "").strip()
    source = (request.args.get("source") or "").strip()
    if action and action not in AUDIT_ACTIONS:
        return failure("invalid_action", "动作参数不合法", 400)
    if source and source not in AUDIT_SOURCES:
        return failure("invalid_source", "来源参数不合法", 400)

    start = end = None
    for field in ("start", "end"):
        raw_value = (request.args.get(field) or "").strip()
        if not raw_value:
            continue
        try:
            parsed = datetime.strptime(raw_value, "%Y-%m-%d").date()
        except ValueError:
            return failure("invalid_date", "日期格式应为 YYYY-MM-DD", 400)
        if field == "start":
            start = parsed
        else:
            end = parsed
    if start and end and start > end:
        return failure("invalid_date_range", "开始日期不能晚于结束日期", 400)

    page = positive_int(request.args.get("page"), 1)
    page_size = positive_int(request.args.get("page_size"), 20, 100)
    try:
        result = db.list_power_audit(
            user_id, action, source, start, end, page, page_size
        )
    except db.DBError:
        return db_unavailable()
    result["filters"] = {
        "user_id": user_id,
        "action": action,
        "source": source,
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
    }
    return jsonify(result)
