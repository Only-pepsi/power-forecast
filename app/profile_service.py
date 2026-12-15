import re

from . import db

CREDIT_CODE_RE = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{18}$")
PHONE_RE = re.compile(r"^1[3-9]\d{9}$")

SHIFT_SYSTEMS = ("单班", "两班", "三班", "连续")
PRODUCTION_STATUSES = ("正常", "检修", "停产", "试生产")

REQUIRED_FIELDS = (
    "enterprise_name",
    "credit_code",
    "contact_name",
    "contact_phone",
    "industry",
    "shift_system",
    "production_status",
)

ALL_FIELDS = REQUIRED_FIELDS + ("alias", "remark")

FIELD_LABELS = {
    "enterprise_name": "企业名称",
    "credit_code": "统一社会信用代码",
    "contact_name": "联系人",
    "contact_phone": "手机号",
    "industry": "行业类型",
    "shift_system": "班制",
    "production_status": "生产状态",
}


class ProfileError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def completeness(profile):
    missing = [
        field
        for field in REQUIRED_FIELDS
        if not (profile or {}).get(field)
    ]
    return {
        "filled": len(REQUIRED_FIELDS) - len(missing),
        "required": len(REQUIRED_FIELDS),
        "missing": missing,
        "complete": not missing,
    }


def serialize_profile(user_id, profile):
    data = {field: None for field in ALL_FIELDS}
    if profile:
        for field in ALL_FIELDS:
            data[field] = profile.get(field)
    data["user_id"] = user_id
    data["completeness"] = completeness(data)
    data["updated_at"] = (profile or {}).get("updated_at")
    return data


def _text(value):
    if value is None:
        return ""
    return str(value).strip()


def validate_profile(payload):
    values = {}

    enterprise_name = _text(payload.get("enterprise_name"))
    if not enterprise_name or len(enterprise_name) > 100:
        raise ProfileError(
            "invalid_enterprise_name", "企业名称不能为空且不超过 100 字"
        )
    values["enterprise_name"] = enterprise_name

    credit_code = _text(payload.get("credit_code")).upper()
    if not CREDIT_CODE_RE.match(credit_code):
        raise ProfileError(
            "invalid_credit_code",
            "统一社会信用代码需为 18 位大写字母或数字，且不含 I/O/Z/S/V",
        )
    values["credit_code"] = credit_code

    contact_name = _text(payload.get("contact_name"))
    if not contact_name or len(contact_name) > 50:
        raise ProfileError("invalid_contact_name", "联系人不能为空且不超过 50 字")
    values["contact_name"] = contact_name

    contact_phone = _text(payload.get("contact_phone"))
    if not PHONE_RE.match(contact_phone):
        raise ProfileError("invalid_contact_phone", "手机号格式不正确")
    values["contact_phone"] = contact_phone

    industry = _text(payload.get("industry"))
    if len(industry) > 50:
        raise ProfileError("invalid_industry", "行业类型不超过 50 字")
    values["industry"] = industry or None

    shift_system = _text(payload.get("shift_system"))
    if shift_system and shift_system not in SHIFT_SYSTEMS:
        raise ProfileError("invalid_shift_system", "班制取值不合法")
    values["shift_system"] = shift_system or None

    production_status = _text(payload.get("production_status"))
    if production_status and production_status not in PRODUCTION_STATUSES:
        raise ProfileError("invalid_production_status", "生产状态取值不合法")
    values["production_status"] = production_status or None

    alias = _text(payload.get("alias"))
    if len(alias) > 100:
        raise ProfileError("invalid_alias", "别名不超过 100 字符")
    values["alias"] = alias or None

    remark = _text(payload.get("remark"))
    if len(remark) > 255:
        raise ProfileError("invalid_remark", "备注不超过 255 字符")
    values["remark"] = remark or None

    return values


def save_profile(user_id, payload):
    values = validate_profile(payload)
    try:
        db.upsert_enterprise_profile(user_id, values)
    except db.DuplicateCreditCode:
        raise ProfileError(
            "credit_code_exists", "统一社会信用代码已被其他企业使用", 409
        ) from None
    return serialize_profile(user_id, db.get_enterprise_profile(user_id))
