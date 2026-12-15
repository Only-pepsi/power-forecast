from flask import (
    Blueprint,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .. import db, import_service, power_service, profile_service
from ..params import positive_int
from ..permissions import is_admin, is_enterprise, login_required, resolve_user_scope
from ..responses import (
    batch_not_found,
    db_unavailable,
    failure,
    forbidden,
    user_not_found,
)

enterprise_bp = Blueprint("enterprise", __name__)


def _record_error(exc):
    extra = {"requires_confirmation": True} if exc.requires_confirmation else {}
    return failure(exc.code, exc.message, exc.status, **extra)


def _record_result(user_id, call, extra=None):
    """power CRUD 共用：企业存在性 + 业务异常 + 库异常映射。"""
    try:
        if not db.user_exists(user_id):
            return user_not_found(user_id)
        result = call()
    except power_service.RecordError as exc:
        return _record_error(exc)
    except db.DBError:
        return db_unavailable()
    if extra:
        result.update(extra)
    return jsonify(result)


def _batch_for_scope(batch_id):
    batch = db.get_import_batch(batch_id)
    if batch is None:
        return None, batch_not_found()
    if is_enterprise():
        own = session.get("enterprise_user_id")
        if not own or int(batch["user_id"]) != int(own):
            return None, forbidden("无权访问其他企业的批次")
    elif not is_admin():
        return None, forbidden("账号无权访问")
    return batch, None


def _finish_batch(payload, close_batch):
    """提交/取消共用的批次归属校验与异常映射。"""
    user_id, error = resolve_user_scope(payload.get("user_id"))
    if error:
        return error
    batch_id = positive_int(payload.get("batch_id"), 0)
    if not batch_id:
        return failure("invalid_batch_id", "batch_id 不合法", 400)
    batch, error = _batch_for_scope(batch_id)
    if error:
        return error
    if int(batch["user_id"]) != int(user_id):
        return forbidden("批次不属于指定企业")
    try:
        return jsonify(close_batch(batch_id, user_id))
    except db.BatchNotFound:
        return batch_not_found()
    except db.BatchNotCommittable:
        return failure("batch_already_committed", "批次已提交或已取消", 409)
    except db.DBError:
        return db_unavailable()


@enterprise_bp.get("/profile")
@login_required
def profile():
    if is_admin():
        return redirect(url_for("admin.enterprises"))
    if not is_enterprise():
        abort(403)
    return render_template(
        "profile.html", profile_user_id=None, profile_mode="enterprise"
    )


@enterprise_bp.get("/data")
@login_required
def data():
    if not (is_admin() or is_enterprise()):
        abort(403)
    return render_template("data.html")


@enterprise_bp.get("/api/enterprise/profile")
@login_required
def get_enterprise_profile():
    user_id, error = resolve_user_scope(request.args.get("user_id"))
    if error:
        return error
    try:
        if not db.user_exists(user_id):
            return user_not_found(user_id)
        profile = db.get_enterprise_profile(user_id)
    except db.DBError:
        return db_unavailable()
    return jsonify(profile_service.serialize_profile(user_id, profile))


@enterprise_bp.put("/api/enterprise/profile")
@login_required
def put_enterprise_profile():
    payload = request.get_json(silent=True) or {}
    user_id, error = resolve_user_scope(payload.get("user_id"))
    if error:
        return error
    try:
        if not db.user_exists(user_id):
            return user_not_found(user_id)
        profile = profile_service.save_profile(user_id, payload)
    except profile_service.ProfileError as exc:
        return failure(exc.code, exc.message, exc.status)
    except db.DBError:
        return db_unavailable()
    return jsonify(profile)


@enterprise_bp.get("/api/enterprise/overview")
@login_required
def enterprise_overview():
    if not is_enterprise():
        return forbidden("仅企业账号使用企业概览")
    enterprise_user_id = session.get("enterprise_user_id")
    if not enterprise_user_id:
        return forbidden("企业账号未绑定企业")
    try:
        result = db.get_enterprise_overview(int(enterprise_user_id))
    except db.DBError:
        return db_unavailable()
    if result is None:
        return user_not_found(enterprise_user_id, "power_clean")
    return jsonify(result)


@enterprise_bp.post("/api/enterprise/import/preview")
@login_required
def preview_import():
    if not (is_admin() or is_enterprise()):
        return forbidden("账号无权导入")
    user_id, error = resolve_user_scope(
        request.form.get("user_id") or request.args.get("user_id")
    )
    if error:
        return error
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return failure("missing_file", "请选择 CSV 或 Excel 文件", 400)
    try:
        if not db.user_exists(user_id):
            return user_not_found(user_id)
        result = import_service.preview_import(user_id, upload, session["user_id"])
    except import_service.ImportFileError as exc:
        return failure(exc.code, exc.message, exc.status)
    except db.DBError:
        return db_unavailable()
    return jsonify(result)


@enterprise_bp.post("/api/enterprise/import/commit")
@login_required
def commit_import():
    payload = request.get_json(silent=True) or {}
    return _finish_batch(
        payload,
        lambda batch_id, user_id: db.commit_import_batch(
            batch_id, user_id, session["user_id"]
        ),
    )


@enterprise_bp.post("/api/enterprise/import/cancel")
@login_required
def cancel_import():
    payload = request.get_json(silent=True) or {}
    return _finish_batch(payload, db.cancel_import_batch)


@enterprise_bp.get("/api/enterprise/import/batches")
@login_required
def list_import_batches():
    if not (is_admin() or is_enterprise()):
        return forbidden("账号无权访问")
    requested = request.args.get("user_id")
    if is_enterprise():
        own = session.get("enterprise_user_id")
        if not own:
            return forbidden("企业账号未绑定企业")
        if requested and str(requested) != str(own):
            return forbidden("无权访问其他企业数据")
        user_id = int(own)
    elif requested:
        user_id = positive_int(requested, 0)
        if not user_id:
            return failure("invalid_user_id", "user_id 必须为正整数", 400)
    else:
        user_id = None

    status = request.args.get("status", "").strip()
    page = positive_int(request.args.get("page"), 1)
    page_size = positive_int(request.args.get("page_size"), 20, 100)
    try:
        result = db.list_import_batches(user_id, status or None, page, page_size)
    except db.DBError:
        return db_unavailable()
    result["status"] = status
    return jsonify(result)


@enterprise_bp.get("/api/enterprise/import/batches/<int:batch_id>")
@login_required
def import_batch_detail(batch_id):
    batch, error = _batch_for_scope(batch_id)
    if error:
        return error
    try:
        detail = import_service.batch_detail(batch_id)
    except db.DBError:
        return db_unavailable()
    if detail is None:
        return batch_not_found()
    return jsonify(detail)


@enterprise_bp.get("/api/enterprise/power")
@login_required
def list_power():
    user_id, error = resolve_user_scope(request.args.get("user_id"))
    if error:
        return error
    return _record_result(
        user_id,
        lambda: power_service.list_records(
            user_id,
            request.args.get("start"),
            request.args.get("end"),
            positive_int(request.args.get("page"), 1),
            positive_int(request.args.get("page_size"), 20, 100),
        ),
        {"user_id": user_id},
    )


@enterprise_bp.post("/api/enterprise/power")
@login_required
def create_power():
    payload = request.get_json(silent=True) or {}
    user_id, error = resolve_user_scope(payload.get("user_id"))
    if error:
        return error
    return _record_result(
        user_id,
        lambda: power_service.create_record(user_id, payload, session["user_id"]),
    )


@enterprise_bp.put("/api/enterprise/power")
@login_required
def update_power():
    payload = request.get_json(silent=True) or {}
    user_id, error = resolve_user_scope(payload.get("user_id"))
    if error:
        return error
    return _record_result(
        user_id,
        lambda: power_service.update_record(user_id, payload, session["user_id"]),
    )


@enterprise_bp.delete("/api/enterprise/power")
@login_required
def delete_power():
    payload = request.get_json(silent=True) or {}
    if payload.get("record_date") is None:
        payload["record_date"] = request.args.get("record_date")
    if payload.get("user_id") is None:
        payload["user_id"] = request.args.get("user_id")
    user_id, error = resolve_user_scope(payload.get("user_id"))
    if error:
        return error

    def remove():
        allow_global_max = bool(payload.get("confirm_global_max")) and is_admin()
        return power_service.delete_record(
            user_id,
            payload,
            session["user_id"],
            allow_global_max,
            confirm_text=payload.get("confirm_text"),
            reason=payload.get("reason"),
        )

    return _record_result(user_id, remove)
