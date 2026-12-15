from functools import wraps

from flask import abort, g, redirect, request, session, url_for

from . import auth_service, db
from .params import positive_int
from .responses import (
    db_unavailable,
    failure,
    forbidden,
    invalid_user_id,
    unauthorized,
)

ROLE_ADMIN = "admin"
ROLE_ENTERPRISE = "enterprise"


def is_logged_in():
    return bool(session.get("user_id"))


def is_admin():
    return session.get("role") == ROLE_ADMIN


def is_enterprise():
    return session.get("role") == ROLE_ENTERPRISE


def _unauthorized_response():
    if request.path.startswith("/api/"):
        return unauthorized()
    return redirect(url_for("auth.login", next=request.path))


def _disabled_response():
    """API 请求额外校验账号状态；页面由 app.before_request 统一处理。"""
    if not request.path.startswith("/api/"):
        return None
    status = g.get("account_status")
    if status is None:
        try:
            status = auth_service.get_account_status(session.get("user_id"))
        except db.DBError:
            return db_unavailable()
    if status != "active":
        session.clear()
        return failure("account_disabled", "账号已被禁用", 401)
    return None


def _role_required(predicate, message):
    """登录态 + 账号状态 + 角色三层校验；predicate 为 None 时只要求登录。"""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not is_logged_in():
                return _unauthorized_response()
            disabled = _disabled_response()
            if disabled is not None:
                return disabled
            if predicate is not None and not predicate():
                if request.path.startswith("/api/"):
                    return forbidden(message)
                abort(403)
            return view(*args, **kwargs)

        return wrapper

    return decorator


login_required = _role_required(None, "")
admin_required = _role_required(is_admin, "需要管理员权限")
enterprise_required = _role_required(is_enterprise, "需要企业账号")


def resolve_user_scope(requested=None):
    """按 session 解析可操作的企业 user_id；返回 (user_id, error_response)。"""
    role = session.get("role")
    if role == ROLE_ENTERPRISE:
        own = session.get("enterprise_user_id")
        if not own:
            return None, forbidden("企业账号未绑定企业")
        if requested not in (None, "") and str(requested) != str(own):
            return None, forbidden("无权访问其他企业数据")
        return int(own), None

    if role == ROLE_ADMIN:
        if requested in (None, ""):
            return None, failure("invalid_user_id", "管理员需指定 user_id", 400)
        user_id = positive_int(requested, 0)
        if not user_id:
            return None, invalid_user_id()
        return user_id, None

    return None, forbidden("账号无权执行该操作")
