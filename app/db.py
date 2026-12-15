from contextlib import contextmanager
from datetime import datetime, time, timedelta

import pymysql
from flask import current_app


class DBError(RuntimeError):
    """数据库不可用；对外只返回通用错误，不暴露连接信息。"""


class DuplicateCreditCode(RuntimeError):
    """统一社会信用代码已被其他企业占用。"""


class RecordExists(RuntimeError):
    """单条用电记录已存在。"""


class RecordNotFound(RuntimeError):
    """单条用电记录不存在。"""


class GlobalMaxProtected(RuntimeError):
    """删除会改变全局最大日期，需要管理员确认。"""


class BatchNotFound(RuntimeError):
    """导入批次不存在。"""


class BatchNotCommittable(RuntimeError):
    """导入批次不是可提交状态。"""


class AccountNotFound(RuntimeError):
    """账号不存在。"""


class AccountProtected(RuntimeError):
    """账号状态变更被保护规则拒绝。"""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


@contextmanager
def get_conn():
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
            read_timeout=10,
            write_timeout=10,
        )
    except pymysql.MySQLError:
        current_app.logger.warning("MySQL 连接失败")
        raise DBError("database unavailable") from None

    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone='+08:00'")
        yield conn
    except pymysql.MySQLError:
        current_app.logger.warning("MySQL 查询失败")
        raise DBError("database unavailable") from None
    finally:
        conn.close()


CACHE_TTL_SECONDS = 30


def cached(key, producer):
    """读缓存包装：测试环境直接穿透，避免用例之间读到旧值。"""
    cache = current_app.extensions.get("ttl_cache")
    if cache is None or current_app.testing:
        return producer()
    return cache.get_or_set(key, producer)


def invalidate_data():
    """任何写操作后调用，让所有读缓存立即失效。"""
    cache = current_app.extensions.get("ttl_cache")
    if cache is not None:
        cache.invalidate()


def get_overview():
    return cached(("overview",), _load_overview)


def _load_overview():
    with get_conn() as conn:
        with conn.cursor() as cur:
            # MAX/MIN 走 idx_clean_date 反向定位，成本可忽略
            cur.execute("SELECT MIN(record_date), MAX(record_date) FROM power_clean")
            start, end = cur.fetchone()
            if end is None:
                return {
                    "enterprise_count": 0,
                    "date_range": {"start": None, "end": None},
                    "total_kwh": 0,
                    "last_30_days": {"start": None, "end": None, "total_kwh": 0},
                }

            last_start = end - timedelta(days=29)
            # 两次 SUM 合并为一次聚簇扫描
            cur.execute(
                "SELECT COALESCE(SUM(power_kwh), 0), "
                "COALESCE(SUM(CASE WHEN record_date >= %s THEN power_kwh END), 0) "
                "FROM power_clean",
                (last_start,),
            )
            total, last_30_total = cur.fetchone()
            # 等价于 COUNT(DISTINCT user_id)，但能走松散索引扫描
            cur.execute(
                "SELECT COUNT(*) FROM "
                "(SELECT user_id FROM power_clean GROUP BY user_id) t"
            )
            enterprise_count = cur.fetchone()[0]

    return {
        "enterprise_count": int(enterprise_count),
        "date_range": {"start": start.isoformat(), "end": end.isoformat()},
        "total_kwh": int(total),
        "last_30_days": {
            "start": last_start.isoformat(),
            "end": end.isoformat(),
            "total_kwh": int(last_30_total),
        },
    }


def get_trend(user_id, granularity):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM power_clean WHERE user_id=%s LIMIT 1", (user_id,)
            )
            if cur.fetchone() is None:
                return None

            if granularity == "day":
                cur.execute(
                    "SELECT record_date, power_kwh FROM power_clean "
                    "WHERE user_id=%s ORDER BY record_date",
                    (user_id,),
                )
                rows = cur.fetchall()
                data = [
                    {"period": record_date.isoformat(), "kwh": int(kwh)}
                    for record_date, kwh in rows
                ]
            else:
                cur.execute(
                    "SELECT DATE_FORMAT(record_date, '%%Y-%%m') AS period, "
                    "SUM(power_kwh) AS kwh FROM power_clean "
                    "WHERE user_id=%s GROUP BY period ORDER BY period",
                    (user_id,),
                )
                rows = cur.fetchall()
                data = [
                    {"period": period, "kwh": int(kwh)} for period, kwh in rows
                ]

    return {"user_id": user_id, "granularity": granularity, "data": data}


def get_max_date():
    return cached(("max_date",), _load_max_date)


def _load_max_date():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(record_date) FROM power_clean")
            return cur.fetchone()[0]


def get_user_bounds(user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT MIN(record_date), MAX(record_date) FROM power_clean "
                "WHERE user_id=%s",
                (user_id,),
            )
            start, end = cur.fetchone()
            if start is None:
                return None
            return start, end


def get_recent_history(user_id, end_date, limit):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT record_date, power_kwh FROM power_clean "
                "WHERE user_id=%s AND record_date <= %s "
                "ORDER BY record_date DESC LIMIT %s",
                (user_id, end_date, limit),
            )
            rows = list(cur.fetchall())
    rows.reverse()
    return [{"date": record_date.isoformat(), "kwh": int(kwh)} for record_date, kwh in rows]


def user_exists(user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM power_clean WHERE user_id=%s LIMIT 1", (user_id,)
            )
            return cur.fetchone() is not None


def get_profile(user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT alias, remark FROM enterprise_profile WHERE user_id=%s",
                (user_id,),
            )
            row = cur.fetchone()
    if not row:
        return {"alias": None, "remark": None}
    return {"alias": row[0], "remark": row[1]}


def upsert_profile(user_id, alias, remark):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO enterprise_profile (user_id, alias, remark) "
                "VALUES (%s, %s, %s) ON DUPLICATE KEY UPDATE "
                "alias=VALUES(alias), remark=VALUES(remark)",
                (user_id, alias, remark),
            )
        conn.commit()
    invalidate_data()
    return {"alias": alias, "remark": remark}


def _sum_between(cur, user_id, start, end):
    cur.execute(
        "SELECT COALESCE(SUM(power_kwh), 0) FROM power_clean "
        "WHERE user_id=%s AND record_date BETWEEN %s AND %s",
        (user_id, start, end),
    )
    return int(cur.fetchone()[0])


def _period_change(cur, user_id, start, end):
    """当前区间与紧邻的等长区间对比，输出电量差与环比百分比。"""
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=(end - start).days)
    current_total = _sum_between(cur, user_id, start, end)
    prev_total = _sum_between(cur, user_id, prev_start, prev_end)
    change = current_total - prev_total
    pct = None if prev_total == 0 else round(change / prev_total * 100, 2)
    return {
        "current": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "total_kwh": current_total,
        },
        "prev": {
            "start": prev_start.isoformat(),
            "end": prev_end.isoformat(),
            "total_kwh": prev_total,
        },
        "change_kwh": change,
        "change_pct": pct,
    }


def get_stats(user_id, start=None, end=None):
    """单企业区间统计：AVG/MIN/MAX/STDDEV、峰谷、环比、日序列。

    区间缺省时以该企业 power_clean 的最新日期为基准向前 30 天（含端点）。
    """
    return cached(("stats", user_id, start, end), lambda: _load_stats(user_id, start, end))


def _load_stats(user_id, start, end):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT MIN(record_date), MAX(record_date) FROM power_clean "
                "WHERE user_id=%s",
                (user_id,),
            )
            first_date, last_date = cur.fetchone()
            if first_date is None:
                return None

            if end is None:
                end = last_date
            if start is None:
                start = end - timedelta(days=29)

            cur.execute(
                "SELECT COUNT(*), COALESCE(AVG(power_kwh), 0), "
                "COALESCE(MIN(power_kwh), 0), COALESCE(MAX(power_kwh), 0), "
                "COALESCE(STDDEV_SAMP(power_kwh), 0), COALESCE(SUM(power_kwh), 0) "
                "FROM power_clean WHERE user_id=%s AND record_date BETWEEN %s AND %s",
                (user_id, start, end),
            )
            n_points, avg_kwh, min_kwh, max_kwh, std_kwh, total_kwh = cur.fetchone()

            series = []
            peak = None
            trough = None
            if n_points:
                cur.execute(
                    "SELECT record_date, power_kwh FROM power_clean "
                    "WHERE user_id=%s AND record_date BETWEEN %s AND %s "
                    "ORDER BY record_date",
                    (user_id, start, end),
                )
                series = [
                    {"date": record_date.isoformat(), "kwh": int(kwh)}
                    for record_date, kwh in cur.fetchall()
                ]
                peak = series[0]
                trough = series[0]
                for item in series:
                    if item["kwh"] > peak["kwh"]:
                        peak = item
                    if item["kwh"] < trough["kwh"]:
                        trough = item

            changes = [
                {"key": "range", "label": "本区间",
                 **_period_change(cur, user_id, start, end)},
                {"key": "week", "label": "近 7 天",
                 **_period_change(cur, user_id, end - timedelta(days=6), end)},
                {"key": "month", "label": "近 30 天",
                 **_period_change(cur, user_id, end - timedelta(days=29), end)},
            ]

    return {
        "user_id": user_id,
        "range": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": (end - start).days + 1,
            "n_points": int(n_points),
        },
        "metrics": {
            "total_kwh": int(total_kwh),
            "avg_kwh": round(float(avg_kwh), 2),
            "min_kwh": int(min_kwh),
            "max_kwh": int(max_kwh),
            "std_kwh": round(float(std_kwh), 2),
        },
        "peak": peak,
        "trough": trough,
        "changes": changes,
        "series": series,
    }


PROFILE_COLUMNS = (
    "enterprise_name",
    "credit_code",
    "contact_name",
    "contact_phone",
    "industry",
    "shift_system",
    "production_status",
    "alias",
    "remark",
)


def get_enterprise_profile(user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT enterprise_name, credit_code, contact_name, contact_phone, "
                "industry, shift_system, production_status, alias, remark, updated_at "
                "FROM enterprise_profile WHERE user_id=%s",
                (user_id,),
            )
            row = cur.fetchone()
    if not row:
        return None
    data = dict(zip(PROFILE_COLUMNS + ("updated_at",), row))
    if data["updated_at"] is not None:
        data["updated_at"] = data["updated_at"].strftime("%Y-%m-%d %H:%M:%S")
    return data


def upsert_enterprise_profile(user_id, values):
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT user_id FROM enterprise_profile "
                    "WHERE credit_code=%s FOR UPDATE",
                    (values.get("credit_code"),),
                )
                owner = cur.fetchone()
                if owner is not None and int(owner[0]) != int(user_id):
                    raise DuplicateCreditCode()

                cur.execute(
                    "SELECT user_id FROM enterprise_profile "
                    "WHERE user_id=%s FOR UPDATE",
                    (user_id,),
                )
                exists = cur.fetchone() is not None

                params = (
                    values.get("enterprise_name"),
                    values.get("credit_code"),
                    values.get("contact_name"),
                    values.get("contact_phone"),
                    values.get("industry"),
                    values.get("shift_system"),
                    values.get("production_status"),
                    values.get("alias"),
                    values.get("remark"),
                )
                if exists:
                    cur.execute(
                        "UPDATE enterprise_profile SET "
                        "enterprise_name=%s, credit_code=%s, contact_name=%s, "
                        "contact_phone=%s, industry=%s, shift_system=%s, "
                        "production_status=%s, alias=%s, remark=%s "
                        "WHERE user_id=%s",
                        params + (user_id,),
                    )
                else:
                    cur.execute(
                        "INSERT INTO enterprise_profile "
                        "(user_id, enterprise_name, credit_code, contact_name, "
                        "contact_phone, industry, shift_system, production_status, "
                        "alias, remark) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (user_id,) + params,
                    )
            conn.commit()
        except DuplicateCreditCode:
            conn.rollback()
            raise
        except pymysql.IntegrityError:
            conn.rollback()
            raise DuplicateCreditCode() from None
    invalidate_data()


def list_enterprises(keyword, page, page_size):
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    keyword = (keyword or "").strip()
    key = ("enterprises", keyword, page, page_size)
    return cached(key, lambda: _load_enterprises(keyword, page, page_size))


def _load_enterprises(keyword, page, page_size):
    where = "1=1"
    params = []
    if keyword:
        like = "%" + keyword + "%"
        clauses = [
            "p.enterprise_name LIKE %s",
            "p.credit_code LIKE %s",
            "p.contact_name LIKE %s",
        ]
        params.extend([like, like, like])
        if keyword.isdigit():
            clauses.append("pc.user_id=%s")
            params.append(int(keyword))
        where = "(" + " OR ".join(clauses) + ")"

    base_from = (
        "FROM (SELECT DISTINCT user_id FROM power_clean) pc "
        "LEFT JOIN enterprise_profile p ON p.user_id=pc.user_id "
        "LEFT JOIN users u ON u.enterprise_user_id=pc.user_id "
    )

    with get_conn() as conn:
        with conn.cursor() as cur:
            # 无筛选时企业总数与概览完全一致，直接复用，省掉一次 DISTINCT 扫描
            total = get_overview()["enterprise_count"] if not keyword else None
            if total is None:
                cur.execute(
                    "SELECT COUNT(DISTINCT pc.user_id) " + base_from + "WHERE " + where,
                    params,
                )
                total = int(cur.fetchone()[0])

            offset = (page - 1) * page_size
            cur.execute(
                "SELECT pc.user_id, p.enterprise_name, p.credit_code, "
                "p.contact_name, p.contact_phone, p.industry, p.shift_system, "
                "p.production_status, p.alias, p.remark, u.username, u.status "
                + base_from
                + "WHERE "
                + where
                + " ORDER BY pc.user_id LIMIT %s OFFSET %s",
                params + [page_size, offset],
            )
            rows = cur.fetchall()

    items = [
        {
            "user_id": int(row[0]),
            "enterprise_name": row[1],
            "credit_code": row[2],
            "contact_name": row[3],
            "contact_phone": row[4],
            "industry": row[5],
            "shift_system": row[6],
            "production_status": row[7],
            "alias": row[8],
            "remark": row[9],
            "username": row[10],
            "account_status": row[11],
        }
        for row in rows
    ]
    pages = (total + page_size - 1) // page_size
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def get_enterprise_overview(user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*), MIN(record_date), MAX(record_date), "
                "COALESCE(SUM(power_kwh), 0) FROM power_clean WHERE user_id=%s",
                (user_id,),
            )
            record_count, start, end, total = cur.fetchone()
            if not record_count:
                return None

            last_start = end - timedelta(days=29)
            cur.execute(
                "SELECT COALESCE(SUM(power_kwh), 0) FROM power_clean "
                "WHERE user_id=%s AND record_date BETWEEN %s AND %s",
                (user_id, last_start, end),
            )
            last_total = cur.fetchone()[0]

            cur.execute(
                "SELECT enterprise_name, alias FROM enterprise_profile "
                "WHERE user_id=%s",
                (user_id,),
            )
            profile = cur.fetchone()

    name = None
    if profile:
        name = profile[0] or profile[1]
    if not name:
        name = "user_id %s" % user_id

    return {
        "user_id": int(user_id),
        "enterprise_name": name,
        "record_count": int(record_count),
        "date_range": {"start": start.isoformat(), "end": end.isoformat()},
        "total_kwh": int(total),
        "last_30_days": {
            "start": last_start.isoformat(),
            "end": end.isoformat(),
            "total_kwh": int(last_total),
        },
    }


def _chunks(values, size):
    for index in range(0, len(values), size):
        yield values[index:index + size]


def _format_time(value):
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else None


def _insert_audit(
    cur, user_id, record_date, action, old_kwh, new_kwh,
    source, batch_id, operator_id, note=None,
):
    cur.execute(
        "INSERT INTO power_change_audit "
        "(user_id, record_date, action, old_kwh, new_kwh, source, "
        "batch_id, operator_id, note) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            user_id, record_date, action, old_kwh, new_kwh,
            source, batch_id, operator_id, note,
        ),
    )


def create_import_batch(user_id, filename, file_type, rows, created_by):
    total_rows = len(rows)
    valid_rows = sum(1 for row in rows if not row.get("error_code"))
    error_rows = total_rows - valid_rows

    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO power_import_batch "
                    "(user_id, filename, file_type, status, total_rows, "
                    "valid_rows, error_rows, created_by) "
                    "VALUES (%s, %s, %s, 'preview', %s, %s, %s, %s)",
                    (
                        user_id, filename, file_type, total_rows,
                        valid_rows, error_rows, created_by,
                    ),
                )
                batch_id = int(cur.lastrowid)
                if rows:
                    values = [
                        (
                            batch_id,
                            row.get("row_no"),
                            row.get("record_date"),
                            row.get("power_kwh"),
                            row.get("error_code"),
                            row.get("error_message"),
                            (row.get("raw_line") or "")[:500],
                        )
                        for row in rows
                    ]
                    for chunk in _chunks(values, 500):
                        cur.executemany(
                            "INSERT INTO power_import_staging "
                            "(batch_id, row_no, record_date, power_kwh, "
                            "error_code, error_message, raw_line) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                            chunk,
                        )
            conn.commit()
        except pymysql.MySQLError:
            conn.rollback()
            raise

    return {
        "batch_id": batch_id,
        "total_rows": total_rows,
        "valid_rows": valid_rows,
        "error_rows": error_rows,
    }


def get_import_batch(batch_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT b.id, b.user_id, b.filename, b.file_type, b.status, "
                "b.total_rows, b.valid_rows, b.error_rows, b.created_by, "
                "b.created_at, b.committed_at, b.note, "
                "p.enterprise_name, u.username "
                "FROM power_import_batch b "
                "LEFT JOIN enterprise_profile p ON p.user_id=b.user_id "
                "LEFT JOIN users u ON u.id=b.created_by "
                "WHERE b.id=%s",
                (batch_id,),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "batch_id": int(row[0]),
        "user_id": int(row[1]),
        "filename": row[2],
        "file_type": row[3],
        "status": row[4],
        "total_rows": int(row[5]),
        "valid_rows": int(row[6]),
        "error_rows": int(row[7]),
        "created_by": row[8],
        "created_at": _format_time(row[9]),
        "committed_at": _format_time(row[10]),
        "note": row[11],
        "enterprise_name": row[12],
        "operator_username": row[13],
    }


def list_import_batches(user_id=None, status=None, page=1, page_size=20):
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    where = []
    params = []
    if user_id is not None:
        where.append("b.user_id=%s")
        params.append(user_id)
    if status:
        where.append("b.status=%s")
        params.append(status)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    base_from = (
        "FROM power_import_batch b "
        "LEFT JOIN enterprise_profile p ON p.user_id=b.user_id "
        "LEFT JOIN users u ON u.id=b.created_by "
        + where_sql
    )

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) " + base_from, params)
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                "SELECT b.id, b.user_id, b.filename, b.file_type, b.status, "
                "b.total_rows, b.valid_rows, b.error_rows, b.created_by, "
                "b.created_at, b.committed_at, b.note, "
                "p.enterprise_name, u.username "
                + base_from
                + " ORDER BY b.id DESC LIMIT %s OFFSET %s",
                params + [page_size, offset],
            )
            rows = cur.fetchall()

    items = [
        {
            "batch_id": int(row[0]),
            "user_id": int(row[1]),
            "filename": row[2],
            "file_type": row[3],
            "status": row[4],
            "total_rows": int(row[5]),
            "valid_rows": int(row[6]),
            "error_rows": int(row[7]),
            "created_by": row[8],
            "created_at": _format_time(row[9]),
            "committed_at": _format_time(row[10]),
            "note": row[11],
            "enterprise_name": row[12],
            "operator_username": row[13],
        }
        for row in rows
    ]
    pages = (total + page_size - 1) // page_size
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def get_import_staging_rows(
    batch_id, only_errors=False, valid_only=False, limit=200
):
    where = "WHERE batch_id=%s"
    if only_errors:
        where += " AND error_code IS NOT NULL"
    elif valid_only:
        where += " AND error_code IS NULL"
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT row_no, record_date, power_kwh, error_code, "
                "error_message, raw_line FROM power_import_staging "
                + where
                + " ORDER BY row_no LIMIT %s",
                (batch_id, int(limit)),
            )
            rows = cur.fetchall()
    return [
        {
            "row_no": int(row[0]),
            "record_date": row[1].isoformat() if row[1] else None,
            "power_kwh": row[2],
            "error_code": row[3],
            "error_message": row[4],
            "raw_line": row[5],
        }
        for row in rows
    ]


def get_power_map(user_id, start, end):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT record_date, power_kwh FROM power_clean "
                "WHERE user_id=%s AND record_date BETWEEN %s AND %s",
                (user_id, start, end),
            )
            rows = cur.fetchall()
    return {row[0]: int(row[1]) for row in rows}


def commit_import_batch(batch_id, user_id, operator_id):
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status, error_rows FROM power_import_batch "
                    "WHERE id=%s AND user_id=%s FOR UPDATE",
                    (batch_id, user_id),
                )
                batch = cur.fetchone()
                if batch is None:
                    raise BatchNotFound()
                if batch[0] != "preview":
                    raise BatchNotCommittable()
                skipped_errors = int(batch[1])

                cur.execute(
                    "SELECT record_date, power_kwh FROM power_import_staging "
                    "WHERE batch_id=%s AND error_code IS NULL "
                    "ORDER BY row_no",
                    (batch_id,),
                )
                valid_rows = cur.fetchall()

                existing = {}
                dates = [row[0] for row in valid_rows]
                for chunk in _chunks(dates, 500):
                    placeholders = ", ".join(["%s"] * len(chunk))
                    cur.execute(
                        "SELECT record_date, power_kwh FROM power_clean "
                        "WHERE user_id=%s AND record_date IN (" + placeholders + ") "
                        "FOR UPDATE",
                        [user_id] + list(chunk),
                    )
                    for record_date, power_kwh in cur.fetchall():
                        existing[record_date] = int(power_kwh)

                inserted = updated = unchanged = 0
                upserts = []
                audits = []
                for record_date, power_kwh in valid_rows:
                    power_kwh = int(power_kwh)
                    old_kwh = existing.get(record_date)
                    if old_kwh is None:
                        inserted += 1
                        audits.append((record_date, "insert", None, power_kwh))
                    elif old_kwh == power_kwh:
                        unchanged += 1
                    else:
                        updated += 1
                        audits.append(
                            (record_date, "update", old_kwh, power_kwh)
                        )
                    upserts.append((user_id, record_date, power_kwh))

                if upserts:
                    for chunk in _chunks(upserts, 500):
                        cur.executemany(
                            "INSERT INTO power_clean "
                            "(user_id, record_date, power_kwh) "
                            "VALUES (%s, %s, %s) "
                            "ON DUPLICATE KEY UPDATE "
                            "power_kwh=VALUES(power_kwh)",
                            chunk,
                        )
                if audits:
                    audit_values = [
                        (
                            user_id, record_date, action, old_kwh, new_kwh,
                            "import", batch_id, operator_id,
                            "导入批次 #%s" % batch_id,
                        )
                        for record_date, action, old_kwh, new_kwh in audits
                    ]
                    for chunk in _chunks(audit_values, 500):
                        cur.executemany(
                            "INSERT INTO power_change_audit "
                            "(user_id, record_date, action, old_kwh, new_kwh, "
                            "source, batch_id, operator_id, note) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            chunk,
                        )

                cur.execute(
                    "UPDATE power_import_batch SET status='committed', "
                    "committed_at=NOW() WHERE id=%s",
                    (batch_id,),
                )
            conn.commit()
        except (BatchNotFound, BatchNotCommittable):
            conn.rollback()
            raise
        except pymysql.MySQLError:
            conn.rollback()
            raise

    invalidate_data()
    return {
        "batch_id": int(batch_id),
        "status": "committed",
        "inserted": inserted,
        "updated": updated,
        "unchanged": unchanged,
        "skipped_errors": skipped_errors,
    }


def cancel_import_batch(batch_id, user_id):
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status FROM power_import_batch "
                    "WHERE id=%s AND user_id=%s FOR UPDATE",
                    (batch_id, user_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise BatchNotFound()
                if row[0] != "preview":
                    raise BatchNotCommittable()
                cur.execute(
                    "UPDATE power_import_batch SET status='cancelled' "
                    "WHERE id=%s",
                    (batch_id,),
                )
            conn.commit()
        except (BatchNotFound, BatchNotCommittable):
            conn.rollback()
            raise
        except pymysql.MySQLError:
            conn.rollback()
            raise
    return {"batch_id": int(batch_id), "status": "cancelled"}


def list_power_records(user_id, start, end, page=1, page_size=20):
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    where = "WHERE user_id=%s AND record_date BETWEEN %s AND %s"
    params = [user_id, start, end]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM power_clean " + where, params)
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                "SELECT record_date, power_kwh FROM power_clean "
                + where
                + " ORDER BY record_date DESC LIMIT %s OFFSET %s",
                params + [page_size, offset],
            )
            rows = cur.fetchall()
    items = [
        {"record_date": row[0].isoformat(), "power_kwh": int(row[1])}
        for row in rows
    ]
    pages = (total + page_size - 1) // page_size
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def create_power_record(user_id, record_date, power_kwh, operator_id):
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM power_clean "
                    "WHERE user_id=%s AND record_date=%s FOR UPDATE",
                    (user_id, record_date),
                )
                if cur.fetchone() is not None:
                    raise RecordExists()
                cur.execute(
                    "INSERT INTO power_clean (user_id, record_date, power_kwh) "
                    "VALUES (%s, %s, %s)",
                    (user_id, record_date, power_kwh),
                )
                _insert_audit(
                    cur, user_id, record_date, "insert", None, power_kwh,
                    "manual", None, operator_id, "单条新增",
                )
            conn.commit()
        except RecordExists:
            conn.rollback()
            raise
        except pymysql.MySQLError:
            conn.rollback()
            raise
    invalidate_data()
    return {"record_date": record_date.isoformat(), "power_kwh": int(power_kwh)}


def update_power_record(user_id, record_date, power_kwh, operator_id):
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT power_kwh FROM power_clean "
                    "WHERE user_id=%s AND record_date=%s FOR UPDATE",
                    (user_id, record_date),
                )
                row = cur.fetchone()
                if row is None:
                    raise RecordNotFound()
                old_kwh = int(row[0])
                if old_kwh == int(power_kwh):
                    conn.rollback()
                    return {
                        "record_date": record_date.isoformat(),
                        "power_kwh": old_kwh,
                        "changed": False,
                    }
                cur.execute(
                    "UPDATE power_clean SET power_kwh=%s "
                    "WHERE user_id=%s AND record_date=%s",
                    (power_kwh, user_id, record_date),
                )
                _insert_audit(
                    cur, user_id, record_date, "update", old_kwh, power_kwh,
                    "manual", None, operator_id, "单条更新",
                )
            conn.commit()
        except RecordNotFound:
            conn.rollback()
            raise
        except pymysql.MySQLError:
            conn.rollback()
            raise
    invalidate_data()
    return {
        "record_date": record_date.isoformat(),
        "power_kwh": int(power_kwh),
        "changed": True,
    }


def delete_power_record(
    user_id, record_date, operator_id, allow_global_max=False, note=None,
):
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT power_kwh FROM power_clean "
                    "WHERE user_id=%s AND record_date=%s FOR UPDATE",
                    (user_id, record_date),
                )
                row = cur.fetchone()
                if row is None:
                    raise RecordNotFound()
                old_kwh = int(row[0])

                cur.execute("SELECT MAX(record_date) FROM power_clean")
                max_date = cur.fetchone()[0]
                if record_date == max_date:
                    cur.execute(
                        "SELECT COUNT(*) FROM power_clean WHERE record_date=%s",
                        (record_date,),
                    )
                    count_on_max = int(cur.fetchone()[0])
                    if (count_on_max <= 1 or int(user_id) == 1) and not allow_global_max:
                        raise GlobalMaxProtected()

                cur.execute(
                    "DELETE FROM power_clean WHERE user_id=%s AND record_date=%s",
                    (user_id, record_date),
                )
                _insert_audit(
                    cur, user_id, record_date, "delete", old_kwh, None,
                    "manual", None, operator_id, note or "单条删除",
                )
            conn.commit()
        except (RecordNotFound, GlobalMaxProtected):
            conn.rollback()
            raise
        except pymysql.MySQLError:
            conn.rollback()
            raise
    invalidate_data()
    return {"record_date": record_date.isoformat(), "old_kwh": old_kwh}


def list_accounts(keyword="", role="", status="", page=1, page_size=20):
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    where = []
    params = []
    keyword = (keyword or "").strip()
    if keyword:
        like = "%" + keyword + "%"
        where.append(
            "(u.username LIKE %s OR u.display_name LIKE %s "
            "OR CAST(u.enterprise_user_id AS CHAR) LIKE %s "
            "OR p.enterprise_name LIKE %s)"
        )
        params.extend([like, like, like, like])
    if role:
        where.append("u.role=%s")
        params.append(role)
    if status:
        where.append("u.status=%s")
        params.append(status)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    base_from = (
        "FROM users u "
        "LEFT JOIN enterprise_profile p ON p.user_id=u.enterprise_user_id "
        + where_sql
    )

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) " + base_from, params)
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                "SELECT u.id, u.username, u.role, u.enterprise_user_id, "
                "u.status, u.display_name, u.last_login_at, u.created_at, "
                "p.enterprise_name "
                + base_from
                + " ORDER BY u.id LIMIT %s OFFSET %s",
                params + [page_size, offset],
            )
            rows = cur.fetchall()

    items = [
        {
            "id": int(row[0]),
            "username": row[1],
            "role": row[2],
            "enterprise_user_id": (
                int(row[3]) if row[3] is not None else None
            ),
            "status": row[4],
            "display_name": row[5],
            "last_login_at": _format_time(row[6]),
            "created_at": _format_time(row[7]),
            "enterprise_name": row[8],
        }
        for row in rows
    ]
    pages = (total + page_size - 1) // page_size
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def set_account_status(account_id, status, operator_id):
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, role, status FROM users WHERE id=%s FOR UPDATE",
                    (account_id,),
                )
                target = cur.fetchone()
                if target is None:
                    raise AccountNotFound()
                target_role, old_status = target[1], target[2]
                if old_status == status:
                    conn.rollback()
                    return {
                        "account_id": int(account_id),
                        "status": status,
                        "changed": False,
                    }
                if status == "disabled":
                    if int(account_id) == int(operator_id):
                        raise AccountProtected("cannot_disable_self")
                    if target_role == "admin":
                        cur.execute(
                            "SELECT id FROM users "
                            "WHERE role='admin' AND status='active' AND id<>%s "
                            "FOR UPDATE",
                            (account_id,),
                        )
                        if not cur.fetchall():
                            raise AccountProtected("last_admin")
                cur.execute(
                    "UPDATE users SET status=%s WHERE id=%s",
                    (status, account_id),
                )
            conn.commit()
        except (AccountNotFound, AccountProtected):
            conn.rollback()
            raise
        except pymysql.MySQLError:
            conn.rollback()
            raise
    invalidate_data()
    return {
        "account_id": int(account_id),
        "status": status,
        "changed": True,
    }


def list_power_audit(
    user_id=None, action=None, source=None, start=None, end=None,
    page=1, page_size=20,
):
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    where = []
    params = []
    if user_id is not None:
        where.append("a.user_id=%s")
        params.append(user_id)
    if action:
        where.append("a.action=%s")
        params.append(action)
    if source:
        where.append("a.source=%s")
        params.append(source)
    if start is not None:
        where.append("a.operated_at >= %s")
        params.append(datetime.combine(start, time.min))
    if end is not None:
        where.append("a.operated_at < %s")
        params.append(datetime.combine(end + timedelta(days=1), time.min))
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    base_from = (
        "FROM power_change_audit a "
        "LEFT JOIN enterprise_profile p ON p.user_id=a.user_id "
        "LEFT JOIN users u ON u.id=a.operator_id "
        + where_sql
    )

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) " + base_from, params)
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                "SELECT a.id, a.user_id, a.record_date, a.action, "
                "a.old_kwh, a.new_kwh, a.source, a.batch_id, a.operator_id, "
                "a.operated_at, a.note, p.enterprise_name, u.username "
                + base_from
                + " ORDER BY a.operated_at DESC, a.id DESC "
                "LIMIT %s OFFSET %s",
                params + [page_size, offset],
            )
            rows = cur.fetchall()

    items = [
        {
            "id": int(row[0]),
            "user_id": int(row[1]),
            "record_date": row[2].isoformat() if row[2] else None,
            "action": row[3],
            "old_kwh": int(row[4]) if row[4] is not None else None,
            "new_kwh": int(row[5]) if row[5] is not None else None,
            "source": row[6],
            "batch_id": row[7],
            "operator_id": row[8],
            "operated_at": _format_time(row[9]),
            "note": row[10],
            "enterprise_name": row[11],
            "operator_username": row[12],
        }
        for row in rows
    ]
    pages = (total + page_size - 1) // page_size
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }
