"""JSON 错误响应的唯一出口。

错误码、中文文案与 HTTP 状态只在本文件定义，各 blueprint 只调用语义函数，
避免同一句文案抄在十几个 except 分支里逐处漂移。
"""

from flask import jsonify


def failure(code, message, status, **extra):
    """(body, status) 二元组，可直接 return，也可塞进 resolve_user_scope 的错误位。"""
    return jsonify(error=code, message=message, **extra), status


def unauthorized(message="请先登录"):
    return failure("unauthorized", message, 401)


def forbidden(message="账号无权执行该操作"):
    return failure("forbidden", message, 403)


def db_unavailable():
    return failure("database_unavailable", "数据库暂不可用", 503)


def invalid_user_id():
    return failure("invalid_user_id", "user_id 必须为正整数", 400)


def user_not_found(user_id, table=None):
    """数据接口带表名（不存在于 power_clean），档案接口只说账号不存在。"""
    scope = f"于 {table}" if table else ""
    return failure("user_not_found", f"user_id={user_id} 不存在{scope}", 404)


def batch_not_found():
    return failure("batch_not_found", "批次不存在", 404)
