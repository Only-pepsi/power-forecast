import re

import pymysql
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{4,50}$")
CREDIT_CODE_RE = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{18}$")
PHONE_RE = re.compile(r"^1[3-9]\d{9}$")


class RegistrationError(Exception):
    """注册校验失败；code 供接口/测试使用，message 面向用户。"""

    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def verify_user(username, password):
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, password_hash, role, enterprise_user_id, status "
                "FROM users WHERE username=%s LIMIT 1",
                (username,),
            )
            row = cur.fetchone()
    if not row:
        return None
    user_id, name, password_hash, role, enterprise_user_id, status = row
    if not check_password_hash(password_hash, password):
        return None
    result = {
        "id": int(user_id),
        "username": name,
        "role": role,
        "enterprise_user_id": (
            int(enterprise_user_id) if enterprise_user_id is not None else None
        ),
    }
    if status != "active":
        result["disabled"] = True
    return result


def mark_login(account_id):
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET last_login_at=NOW() WHERE id=%s", (account_id,)
            )
        conn.commit()


def get_account_status(account_id):
    """账号状态只读且读多写少；写入走 db.set_account_status，会整体失效。"""
    return db.cached(
        ("account_status", account_id),
        lambda: _load_account_status(account_id),
    )


def _load_account_status(account_id):
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM users WHERE id=%s", (account_id,))
            row = cur.fetchone()
    return row[0] if row else None


def _registration_error(code, message, status=400):
    raise RegistrationError(code, message, status)


def register_enterprise(data, password, password_confirm):
    username = (data.get("username") or "").strip()
    enterprise_name = (data.get("enterprise_name") or "").strip()
    credit_code = (data.get("credit_code") or "").strip().upper()
    contact_name = (data.get("contact_name") or "").strip()
    contact_phone = (data.get("contact_phone") or "").strip()
    raw_user_id = (data.get("enterprise_user_id") or "").strip()

    if not USERNAME_RE.match(username):
        _registration_error("invalid_username", "用户名需为 4–50 位字母、数字或下划线")
    if len(password) < 8 or len(password) > 128:
        _registration_error("invalid_password", "密码长度需为 8–128 位")
    if password != password_confirm:
        _registration_error("password_mismatch", "两次输入的密码不一致")
    try:
        enterprise_user_id = int(raw_user_id)
    except (TypeError, ValueError):
        _registration_error("invalid_user_id", "企业编号必须为正整数")
    if enterprise_user_id <= 0:
        _registration_error("invalid_user_id", "企业编号必须为正整数")
    if not enterprise_name or len(enterprise_name) > 100:
        _registration_error("invalid_enterprise_name", "企业名称不能为空且不超过 100 字")
    if not CREDIT_CODE_RE.match(credit_code):
        _registration_error(
            "invalid_credit_code", "统一社会信用代码需为 18 位大写字母或数字"
        )
    if not contact_name or len(contact_name) > 50:
        _registration_error("invalid_contact_name", "联系人不能为空且不超过 50 字")
    if not PHONE_RE.match(contact_phone):
        _registration_error("invalid_contact_phone", "手机号格式不正确")

    with db.get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM power_clean WHERE user_id=%s LIMIT 1",
                    (enterprise_user_id,),
                )
                if cur.fetchone() is None:
                    _registration_error(
                        "user_not_found",
                        "企业编号在 power_clean 中不存在",
                    )
                cur.execute(
                    "SELECT 1 FROM users WHERE username=%s LIMIT 1", (username,)
                )
                if cur.fetchone() is not None:
                    _registration_error(
                        "username_exists", "用户名已被注册", 409
                    )
                cur.execute(
                    "SELECT 1 FROM users WHERE enterprise_user_id=%s LIMIT 1",
                    (enterprise_user_id,),
                )
                if cur.fetchone() is not None:
                    _registration_error(
                        "enterprise_already_bound", "该企业已绑定账号", 409
                    )
                cur.execute(
                    "SELECT 1 FROM enterprise_profile "
                    "WHERE credit_code=%s AND user_id<>%s LIMIT 1",
                    (credit_code, enterprise_user_id),
                )
                if cur.fetchone() is not None:
                    _registration_error(
                        "credit_code_exists", "统一社会信用代码已被使用", 409
                    )

                cur.execute(
                    "INSERT INTO users "
                    "(username, password_hash, role, enterprise_user_id, status, display_name) "
                    "VALUES (%s, %s, 'enterprise', %s, 'active', %s)",
                    (
                        username,
                        generate_password_hash(password),
                        enterprise_user_id,
                        enterprise_name,
                    ),
                )
                account_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO enterprise_profile "
                    "(user_id, enterprise_name, credit_code, contact_name, contact_phone) "
                    "VALUES (%s, %s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "enterprise_name=VALUES(enterprise_name), "
                    "credit_code=VALUES(credit_code), "
                    "contact_name=VALUES(contact_name), "
                    "contact_phone=VALUES(contact_phone)",
                    (
                        enterprise_user_id,
                        enterprise_name,
                        credit_code,
                        contact_name,
                        contact_phone,
                    ),
                )
            conn.commit()
        except RegistrationError:
            conn.rollback()
            raise
        except pymysql.IntegrityError as exc:
            conn.rollback()
            message = str(exc)
            if "uk_users_username" in message:
                _registration_error("username_exists", "用户名已被注册", 409)
            if "uk_users_enterprise" in message:
                _registration_error(
                    "enterprise_already_bound", "该企业已绑定账号", 409
                )
            if "uk_profile_credit_code" in message:
                _registration_error(
                    "credit_code_exists", "统一社会信用代码已被使用", 409
                )
            _registration_error("duplicate", "账号或企业信息重复", 409)
        except pymysql.MySQLError:
            conn.rollback()
            raise

    db.invalidate_data()
    return {
        "account_id": int(account_id),
        "enterprise_user_id": enterprise_user_id,
        "username": username,
    }
