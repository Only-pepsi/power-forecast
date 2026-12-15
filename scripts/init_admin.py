# -*- coding: utf-8 -*-
"""交互式初始化或重置管理员账号。

用法（项目根目录）：
    python scripts/init_admin.py --username admin
密码仅从终端交互输入，使用 werkzeug 哈希后写入 users，不落盘、不打印。
执行前需先应用 scripts/sql/007_app_user.sql。
"""
import argparse
import getpass
import re
import sys
from pathlib import Path

import pymysql
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{2,50}$")


def main():
    parser = argparse.ArgumentParser(description="初始化/重置管理员账号")
    parser.add_argument("--username", default="admin", help="管理员用户名")
    args = parser.parse_args()
    username = args.username.strip()

    if not USERNAME_RE.match(username):
        raise SystemExit("用户名需为 2–50 位字母、数字或下划线")

    password = getpass.getpass("管理员密码: ")
    password_confirm = getpass.getpass("再次输入密码: ")
    if len(password) < 8:
        raise SystemExit("密码长度至少 8 位")
    if password != password_confirm:
        raise SystemExit("两次输入的密码不一致")

    cfg = load_config()
    conn = pymysql.connect(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
        charset=cfg["DB_CHARSET"],
        autocommit=False,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone='+08:00'")
            cur.execute(
                "INSERT INTO users "
                "(username, password_hash, role, enterprise_user_id, status, display_name) "
                "VALUES (%s, %s, 'admin', NULL, 'active', '系统管理员') "
                "ON DUPLICATE KEY UPDATE "
                "password_hash=VALUES(password_hash), "
                "role='admin', enterprise_user_id=NULL, status='active', "
                "display_name=VALUES(display_name)",
                (username, generate_password_hash(password)),
            )
        conn.commit()
    finally:
        conn.close()

    print("管理员账号已初始化/更新:", username)


if __name__ == "__main__":
    main()
