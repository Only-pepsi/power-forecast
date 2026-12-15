# -*- coding: utf-8 -*-
"""按 P1_data_cleaning.py 的规则清洗 tianchi_power.csv 并导入 power_clean。

用法（项目根目录）：python scripts/import_clean.py
连接信息来自环境变量，未设置时读取项目根 .env。
"""
import os
import time
from pathlib import Path

import pandas as pd
import pymysql

ROOT = Path(__file__).resolve().parents[1]
KEYS = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_CHARSET"]


def load_config():
    cfg = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                cfg[key.strip()] = value.strip()
    for key in KEYS:
        if os.environ.get(key):
            cfg[key] = os.environ[key]
    missing = [key for key in KEYS if not cfg.get(key)]
    if missing:
        raise SystemExit("缺少连接配置: " + ", ".join(missing))
    return cfg


def load_clean_frame():
    df = pd.read_csv(ROOT / "tianchi_power.csv")
    df["record_date"] = pd.to_datetime(df["record_date"])
    df = df.sort_values(["user_id", "record_date"]).reset_index(drop=True)

    df = df[df["power_consumption"].notna()]
    df = df[df["power_consumption"] > 0]
    df = df[df["power_consumption"] < 1e7]

    # P1: COLD_START_DAYS = 2
    df = df[df.groupby("user_id")["record_date"].rank("dense") > 2]
    df = df.drop_duplicates(["user_id", "record_date"])
    return df


def main():
    df = load_clean_frame()
    rows = [
        (int(row.user_id), row.record_date.date(), int(row.power_consumption))
        for row in df.itertuples()
    ]
    print("clean_rows_to_insert:", len(rows))

    cfg = load_config()
    conn = pymysql.connect(
        host=cfg["DB_HOST"],
        port=int(cfg["DB_PORT"]),
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
        charset=cfg["DB_CHARSET"],
        autocommit=False,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone='+08:00'")
            cur.execute("TRUNCATE TABLE power_clean")
            started = time.time()
            for i in range(0, len(rows), 10000):
                cur.executemany(
                    "INSERT INTO power_clean (user_id, record_date, power_kwh) "
                    "VALUES (%s, %s, %s)",
                    rows[i:i + 10000],
                )
            conn.commit()
            print("insert_seconds:", round(time.time() - started, 2))
            cur.execute(
                "SELECT COUNT(*), MIN(record_date), MAX(record_date), SUM(power_kwh) "
                "FROM power_clean"
            )
            print("db_clean:", cur.fetchone())
            cur.execute(
                "SELECT COUNT(*) FROM (SELECT user_id, record_date FROM power_clean "
                "GROUP BY user_id, record_date HAVING COUNT(*) > 1) t"
            )
            print("db_clean_duplicates:", cur.fetchone()[0])
    finally:
        conn.close()


if __name__ == "__main__":
    main()
