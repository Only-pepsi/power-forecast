from flask import (
    Flask,
    abort,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from . import auth_service, db
from .cache import TTLCache
from .config import load_config

PROTECTED_ENDPOINTS = {
    "pages.dashboard",
    "pages.trend",
    "pages.forecast",
    "pages.backtest",
    "pages.explain",
    "pages.stats",
    "pages.advice",
    "enterprise.profile",
    "enterprise.data",
    "admin.enterprises",
    "admin.enterprise_edit",
    "admin.users",
    "admin.imports",
    "admin.audit",
}

# 仅管理员可访问的页面 endpoint
ADMIN_ENDPOINTS = {
    "admin.enterprises",
    "admin.enterprise_edit",
    "admin.users",
    "admin.imports",
    "admin.audit",
}


def create_app():
    app = Flask(__name__)
    app.config.update(load_config())
    app.extensions["ttl_cache"] = TTLCache(db.CACHE_TTL_SECONDS)

    @app.before_request
    def require_login():
        endpoint = request.endpoint
        if endpoint not in PROTECTED_ENDPOINTS:
            return None
        if not session.get("user_id"):
            return redirect(url_for("auth.login", next=request.path))
        try:
            status = auth_service.get_account_status(session["user_id"])
        except db.DBError:
            return render_template(
                "login.html",
                error="数据库暂不可用",
                next_url=request.path,
                registered=False,
            ), 503
        if status != "active":
            session.clear()
            return redirect(url_for("auth.login", next=request.path))
        g.account_status = status
        if endpoint in ADMIN_ENDPOINTS and session.get("role") != "admin":
            abort(403)
        return None

    @app.context_processor
    def inject_role_scope():
        return {
            "is_admin": session.get("role") == "admin",
            "is_enterprise": session.get("role") == "enterprise",
            "scope_user_id": session.get("enterprise_user_id"),
        }

    from .blueprints.admin import admin_api_bp, admin_bp
    from .blueprints.api import api_bp
    from .blueprints.auth import auth_bp
    from .blueprints.enterprise import enterprise_bp
    from .blueprints.health import health_bp
    from .blueprints.main import main_bp
    from .blueprints.pages import pages_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(health_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(enterprise_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(admin_api_bp)

    from . import forecast_service

    with app.app_context():
        forecast_service.preload_model()
    return app
