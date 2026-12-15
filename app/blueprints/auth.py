from flask import (
    Blueprint,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .. import auth_service, db

auth_bp = Blueprint("auth", __name__)

FORM_FIELDS = (
    "enterprise_name",
    "credit_code",
    "contact_name",
    "contact_phone",
    "enterprise_user_id",
    "username",
)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("pages.dashboard"))

    next_url = request.args.get("next", "")
    registered = request.args.get("registered") == "1"
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        next_url = request.form.get("next", "")
        try:
            user = auth_service.verify_user(username, password)
        except db.DBError:
            return render_template(
                "login.html", error="数据库暂不可用", next_url=next_url
            ), 503
        if user and user.get("disabled"):
            return render_template(
                "login.html", error="账号已被禁用", next_url=next_url
            ), 403
        if user:
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            if user.get("enterprise_user_id") is not None:
                session["enterprise_user_id"] = user["enterprise_user_id"]
            try:
                auth_service.mark_login(user["id"])
            except db.DBError:
                pass
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("pages.dashboard"))
        error = "用户名或密码错误"
        return render_template(
            "login.html", error=error, next_url=next_url
        ), 401

    return render_template(
        "login.html", error=error, next_url=next_url, registered=registered
    )


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("pages.dashboard"))

    form = {}
    error = None
    if request.method == "POST":
        form = {
            key: request.form.get(key, "").strip() for key in FORM_FIELDS
        }
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        try:
            auth_service.register_enterprise(form, password, password_confirm)
        except auth_service.RegistrationError as exc:
            return render_template(
                "register.html", error=exc.message, form=form
            ), exc.status
        except db.DBError:
            return render_template(
                "register.html", error="数据库暂不可用", form=form
            ), 503
        return redirect(url_for("auth.login", registered="1"))

    return render_template("register.html", error=error, form=form)


@auth_bp.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
