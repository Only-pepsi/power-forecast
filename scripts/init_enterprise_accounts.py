# -*- coding: utf-8 -*-
"""批量为 power_clean 中的企业初始化登录账号（幂等，可重复执行）。

用法（项目根目录）：
    python scripts/init_enterprise_accounts.py               # 默认统一密码 123456
    python scripts/init_enterprise_accounts.py --password Xxx

规则（对应 decisions.md D23 / D43）：
- 账号 = user_id 左补零到 6 位，如 user_id=1 -> 000001；
- role='enterprise'，绑定 enterprise_user_id，status='active'；
- 密码用 werkzeug 哈希后写入 users，不落盘、不打印、不存明文；
- 已存在同名账号时仅重置密码并校正角色/绑定/状态（幂等）；
- 同时为每家写 enterprise_profile.enterprise_name 与 alias = "企业 {user_id}" 占位名，
  均在为空时写入、不覆盖已填真实值（趋势/预测页经 /api/profile 读 alias 显示 "企业 N"）。

执行前需先应用 scripts/sql/007_app_user.sql。
"""
import argparse
import sys
from pathlib import Path

import pymysql
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402

DEFAULT_PASSWORD = "123456"


def account_username(user_id):
    return str(user_id).zfill(6)


def placeholder_name(user_id):
    return "企业 %s" % user_id


def main():
    parser = argparse.ArgumentParser(description="批量为企业初始化登录账号")
    parser.add_argument(
        "--password",
        default=DEFAULT_PASSWORD,
        help="企业账号统一密码（默认 %(default)s，仅哈希入库）",
    )
    args = parser.parse_args()
    if not args.password:
        raise SystemExit("密码不能为空")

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
    password_hash = generate_password_hash(args.password)
    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone='+08:00'")
            cur.execute("SELECT DISTINCT user_id FROM power_clean ORDER BY user_id")
            user_ids = [row[0] for row in cur.fetchall()]
            for user_id in user_ids:
                cur.execute(
                    "INSERT INTO users "
                    "(username, password_hash, role, enterprise_user_id, status) "
                    "VALUES (%s, %s, 'enterprise', %s, 'active') "
                    "ON DUPLICATE KEY UPDATE "
                    "password_hash=VALUES(password_hash), role='enterprise', "
                    "enterprise_user_id=VALUES(enterprise_user_id), status='active'",
                    (account_username(user_id), password_hash, user_id),
                )
                cur.execute(
                    "INSERT INTO enterprise_profile (user_id, enterprise_name, alias) "
                    "VALUES (%s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "enterprise_name=IF(enterprise_name IS NULL OR enterprise_name='', "
                    "VALUES(enterprise_name), enterprise_name), "
                    "alias=IF(alias IS NULL OR alias='', VALUES(alias), alias)",
                    (user_id, placeholder_name(user_id), placeholder_name(user_id)),
                )
        conn.commit()
    finally:
        conn.close()

    print("企业账号与占位名初始化完成：共处理 %d 家企业" % len(user_ids))


if __name__ == "__main__":
    main()
