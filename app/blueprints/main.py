from flask import Blueprint, redirect, session, url_for

main_bp = Blueprint("main", __name__)


@main_bp.get("/")
def index():
    if session.get("user_id"):
        return redirect(url_for("pages.dashboard"))
    return redirect(url_for("auth.login"))
