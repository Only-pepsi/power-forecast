import pymysql
from flask import Blueprint, current_app, jsonify

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health():
    return jsonify(status="ok")


@health_bp.get("/db-health")
def db_health():
    cfg = current_app.config
    try:
        conn = pymysql.connect(
            host=cfg["DB_HOST"],
            port=cfg["DB_PORT"],
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            charset=cfg["DB_CHARSET"],
            connect_timeout=3,
        )
    except Exception as exc:
        return jsonify(status="error", error=str(exc)), 503

    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone='+08:00'")
            cur.execute(
                "SELECT VERSION(), @@character_set_database, "
                "@@collation_database, @@time_zone, NOW()"
            )
            db_version, charset, collation, time_zone, now = cur.fetchone()
    finally:
        conn.close()

    return jsonify(
        status="ok",
        version=db_version,
        charset=charset,
        collation=collation,
        time_zone=time_zone,
        now=str(now),
    )
