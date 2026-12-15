"""文档规则的可执行版本。

`docs/handoff.docx`（原 `handoff.md`，内容已并入 `ai-handoff.md`）里原先靠人（或 AI）
记住的约束，凡能自动判定的都移到这里；文档只保留无法自动验证的部分（重启 Flask、不碰 Git、
答辩口径等）。

规则与测试的对应关系（改代码前先看这里）。出处列的「交接文档 §N」沿用 2026-12-14 Markdown 版
的章节号，对应内容现见 `docs/ai-handoff.md` §6（约束）与 §7.5（改动入口）：

| 规则 | 出处 | 测试 |
|---|---|---|
| 依赖全部 `==` 锁定 | 交接文档 §2 | test_requirements_all_pinned |
| 禁 CDN、静态资源本地 | 交接文档 §2、§7.4 | test_no_external_assets |
| ECharts 用本地 vendor | 交接文档 §2 | test_echarts_is_local |
| 唯一 CSS，不引框架 | 交接文档 §7.4 | test_single_stylesheet_no_framework |
| 禁 SQLite / Streamlit / Spark | 交接文档 §7.1 | test_forbidden_stack_absent |
| 密码只从 `.env` 读 | D10/D12、交接文档 §7.1 | test_password_comes_from_env |
| 文档不写密码明文 | 交接文档 §7.1 | test_docs_carry_no_secret |
| 原始 CSV 不被覆盖 | D1、交接文档 §7.1 | test_original_csv_untouched |
| `power_raw` 只读 | D13 | test_power_raw_is_read_only |
| 清洗规则（无 <=0 / >=1e7） | D8、D11 | test_clean_rows_within_range |
| `power_clean` 主键去重 | D8、§3 | test_clean_table_primary_key |
| 最近 30 天不用 `NOW()` | D14 | test_last_30_days_uses_max_record_date |
| 组合权重两处同口径 | D30 | test_blend_weight_schedule_in_sync |
| 回测表与 JSON 一致 | D16/D17 | test_backtest_markdown_matches_json |
| LightGBM 不劣于季节朴素 | D30 | test_lightgbm_beats_seasonal_naive |
| 9 窗口 / seed 42 / 08-31 补充 | D17 | test_backtest_protocol |
| 读缓存：测试穿透、写入失效 | D30 | test_cache_bypassed_in_testing / test_cache_invalidated_on_write |
| 图表单一来源 | D30 | test_figures_single_source |
| 特征工程只在 core/features.py | D33 | test_feature_engineering_single_source |
| 错误响应/参数解析单一出口 | D35 | test_http_scaffolding_single_source |
| 导航链接与会话 | §4、§7.4 | test_nav_links_and_anonymous_login |
| 三态明确 | §7.4 | test_templates_have_three_states |
| 响应式断点 | §7.4 | test_responsive_breakpoints |
"""

import hashlib
import json
import re
from pathlib import Path

from app import db
from app.config import load_config

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "app" / "templates"
SOURCES = [
    *sorted((ROOT / "app").rglob("*.py")),
    *sorted((ROOT / "core").rglob("*.py")),
    *sorted((ROOT / "scripts").rglob("*.py")),
    ROOT / "run.py",
]
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]


def read(path):
    return Path(path).read_text(encoding="utf-8")


# ===== 依赖与技术栈 =====


def test_requirements_all_pinned():
    """依赖必须逐条 `==` 锁定，避免环境漂移（交接文档 §2）。"""
    lines = [
        line.strip()
        for line in read(ROOT / "requirements.txt").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert lines
    for line in lines:
        assert re.fullmatch(r"[A-Za-z0-9_.\-]+==[^\s=]+", line), line


def test_forbidden_stack_absent():
    """不用 SQLite / Streamlit / Hadoop / Spark（交接文档 §7.1）。"""
    banned = re.compile(r"^\s*(?:import|from)\s+(sqlite3|streamlit|pyspark)\b", re.M)
    for path in SOURCES:
        match = banned.search(read(path))
        assert match is None, "%s 引入了禁用技术栈：%s" % (path.name, match.group(1))
    requirements = read(ROOT / "requirements.txt").lower()
    for name in ("sqlite", "streamlit", "pyspark"):
        assert name not in requirements


def test_password_comes_from_env(monkeypatch):
    """密码只从 `.env` / 环境变量读取，代码里不得有可用默认值（D10/D12）。"""
    monkeypatch.setenv("DB_PASSWORD", "sentinel-from-env")
    assert load_config()["DB_PASSWORD"] == "sentinel-from-env"
    source = read(ROOT / "app" / "config.py")
    match = re.search(r'"DB_PASSWORD":\s*os\.environ\.get\("DB_PASSWORD",\s*"([^"]*)"\)', source)
    assert match is not None, "config.py 必须用 os.environ.get 读取 DB_PASSWORD"
    assert match.group(1) == "", "DB_PASSWORD 不能有默认值"


def test_docs_carry_no_secret():
    """文档不记录密码明文（交接文档 §7.1）。"""
    pattern = re.compile(r"""DB_PASSWORD\s*=\s*[^\s$/{'"`]{4,}""")
    for path in DOCS:
        match = pattern.search(read(path))
        assert match is None, "%s 疑似写入密码明文" % path.name


# ===== 数据与模型口径 =====


def test_original_csv_untouched():
    """原始 CSV 只读，内容不得被改写（D1）。"""
    csv_path = ROOT / "tianchi_power.csv"
    assert csv_path.exists(), "缺少原始数据文件"
    digest = hashlib.md5()
    with csv_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    assert digest.hexdigest() == "af664aa8a61ef69d53a90ec076d99dda"


def test_power_raw_is_read_only():
    """`power_raw` 只做治理/校验，业务代码不得写它（D13）。"""
    write = re.compile(
        r"(?i)\b(insert\s+into|replace\s+into|update|delete\s+from|truncate)\s+`?power_raw"
    )
    for path in SOURCES:
        match = write.search(read(path))
        assert match is None, "%s 写了 power_raw" % path.name


def _db_function(name):
    text = read(ROOT / "app" / "db.py")
    start = text.index("def %s(" % name)
    end = text.find("\ndef ", start + 1)
    return text[start : end if end > 0 else len(text)].upper()


def test_last_30_days_uses_max_record_date():
    """最近 30 天窗口以 MAX(record_date) 回推，不用 NOW()/CURDATE()（D14）。"""
    for name in ("_load_overview", "_load_stats"):
        body = _db_function(name)
        assert "MAX(RECORD_DATE)" in body, name
        assert "TIMEDELTA(DAYS=29)" in body, name
        assert "NOW()" not in body and "CURDATE()" not in body, name


def test_clean_rows_within_range(app):
    """清洗后不应出现 <=0 或 >=1e7 的记录（D8）。"""
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM power_clean "
                    "WHERE power_kwh IS NULL OR power_kwh <= 0 OR power_kwh >= 10000000"
                )
                assert cur.fetchone()[0] == 0


def test_clean_table_primary_key(app):
    """`power_clean` 以 (user_id, record_date) 去重（D8、§3）。"""
    with app.app_context():
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='power_clean' "
                    "AND CONSTRAINT_NAME='PRIMARY' ORDER BY ORDINAL_POSITION"
                )
                assert [row[0] for row in cur.fetchall()] == ["user_id", "record_date"]


def _blend_constants(path):
    text = read(path)
    step = re.search(r"^BLEND_STEP\s*=\s*([0-9.]+)", text, re.M)
    floor = re.search(r"^BLEND_FLOOR\s*=\s*([0-9.]+)", text, re.M)
    assert step and floor, "%s 缺少 BLEND_STEP/BLEND_FLOOR" % path.name
    return float(step.group(1)), float(floor.group(1))


def test_blend_weight_schedule_in_sync():
    """线上与回测的组合权重必须同口径，且等于文档记录的值（D30）。"""
    online = _blend_constants(ROOT / "app" / "forecast_service.py")
    offline = _blend_constants(ROOT / "scripts" / "backtest.py")
    assert online == offline, "forecast_service.py 与 backtest.py 权重参数不一致"
    step, floor = online
    weights = [max(floor, 1.0 - step * (h - 1)) for h in range(1, 8)]
    assert weights == [1.0, 0.75, 0.5, 0.25, 0.25, 0.25, 0.25]


def test_backtest_protocol():
    """9 个滚动窗口、seed=42、08-31 单列（D17）。"""
    data = json.loads(read(ROOT / "docs" / "backtest_results.json"))
    protocol = data["protocol"]
    assert protocol["seed"] == 42
    assert len(protocol["windows"]) == 9
    assert protocol["main_start"] == "2016-06-29"
    assert protocol["main_end"] == "2016-08-30"
    assert protocol["supplement"] == "2016-08-31"


def test_backtest_markdown_matches_json():
    """文档表格数字必须由 JSON 生成，禁止手改（D16/D17）。"""
    data = json.loads(read(ROOT / "docs" / "backtest_results.json"))
    markdown = read(ROOT / "docs" / "backtest_results.md")
    assert "%.4f" % data["full_sample"]["lightgbm"]["wape"] in markdown
    assert "%.4f" % data["full_sample"]["seasonal_naive"]["wape"] in markdown
    assert "%.4f" % data["common_sample"]["lightgbm"]["wape"] in markdown
    weights = data["deployed_blend"]["weights"]
    assert " / ".join("%.2f" % value for value in weights) in markdown


def test_lightgbm_beats_seasonal_naive():
    """D30 的结论：组合后的线上口径 WAPE 必须优于季节朴素。"""
    data = json.loads(read(ROOT / "docs" / "backtest_results.json"))
    for key in ("full_sample", "common_sample"):
        model = data[key]["lightgbm"]["wape"]
        naive = data[key]["seasonal_naive"]["wape"]
        assert model < naive, "%s：LightGBM %.4f 未优于季节朴素 %.4f" % (key, model, naive)


# ===== 缓存 =====


def test_cache_bypassed_in_testing(app):
    """测试环境直接穿透缓存，避免用例互相污染（D30）。"""
    calls = []

    def producer():
        calls.append(1)
        return len(calls)

    with app.app_context():
        first = db.cached(("doc-rule",), producer)
        second = db.cached(("doc-rule",), producer)
    assert (first, second) == (1, 2)


def test_cache_invalidated_on_write(app):
    """写操作后读缓存立即失效，TTL 只兜底（D30）。"""
    calls = []

    def producer():
        calls.append(1)
        return len(calls)

    app.config["TESTING"] = False
    with app.app_context():
        first = db.cached(("doc-rule-cache",), producer)
        second = db.cached(("doc-rule-cache",), producer)
        db.invalidate_data()
        third = db.cached(("doc-rule-cache",), producer)
    assert first == second == 1, "缓存未生效"
    assert third == 2, "写操作后未失效"


# ===== 前端约定 =====


def test_no_external_assets():
    """禁 CDN：模板不得引用外链（交接文档 §2、§7.4）。"""
    for path in TEMPLATES.glob("*.html"):
        text = read(path)
        assert "http://" not in text and "https://" not in text, path.name


def test_echarts_is_local():
    """ECharts 只用本地 vendor 文件。"""
    vendor = ROOT / "app" / "static" / "vendor" / "echarts.min.js"
    assert vendor.exists() and vendor.stat().st_size > 500_000
    for path in TEMPLATES.glob("*.html"):
        text = read(path)
        if "echarts.init" in text:
            assert "filename='vendor/echarts.min.js'" in text, path.name


def test_single_stylesheet_no_framework():
    """样式集中在 app.css，不引 CSS 框架、不写内联 style 块。"""
    sheets = sorted(path.name for path in (ROOT / "app" / "static" / "css").iterdir())
    assert sheets == ["app.css"]
    for path in TEMPLATES.glob("*.html"):
        text = read(path).lower()
        assert "<style" not in text, path.name
        for framework in ("bootstrap", "tailwind", "foundation", "bulma"):
            assert framework not in text, "%s 引用了 %s" % (path.name, framework)


def test_responsive_breakpoints():
    """响应式断点保持 1100 / 960 / 640（交接文档 §7.4）。"""
    css = read(ROOT / "app" / "static" / "css" / "app.css")
    for width in (1100, 960, 640):
        assert "@media (max-width: %dpx)" % width in css


def test_nav_links_and_anonymous_login(app):
    """登录后导航齐全；未登录不渲染业务导航（§4、§7.4）。"""
    base = read(TEMPLATES / "base.html")
    for href in ("/dashboard", "/trend", "/forecast", "/backtest",
                 "/explain", "/stats", "/advice"):
        assert 'href="%s"' % href in base, href
    body = app.test_client().get("/login").get_data(as_text=True)
    assert '<nav class="nav">' not in body, "未登录不应渲染业务导航"
    assert 'href="/logout"' not in body


def test_templates_have_three_states():
    """数据页必须有错误提示与加载/空态容器，不得静默留白（§7.4）。"""
    for name in ("dashboard", "trend", "forecast", "stats", "explain", "advice"):
        text = read(TEMPLATES / (name + ".html"))
        assert "alert-error" in text, name
        assert 'class="state' in text, name


def test_figures_single_source(logged_client):
    """图表只在 docs/figures 保存一份，经 pages.figure 提供（D30）。"""
    assert not (ROOT / "app" / "static" / "figures").exists()
    names = sorted(path.name for path in (ROOT / "docs" / "figures").glob("*.png"))
    assert names, "docs/figures 为空"
    response = logged_client.get("/figures/" + names[0])
    assert response.status_code == 200
    assert response.mimetype == "image/png"
    for name in ("backtest.html", "explain.html"):
        text = read(TEMPLATES / name)
        assert "pages.figure" in text
        assert "filename='figures" not in text


def test_feature_engineering_single_source():
    """特征列、滞后与滚动统计只能在 core/features.py 定义（D33）。"""
    owners = {"FEATURES = [", "def add_features(", "def make_row(", "lag_14\"] ="}
    files = [p for root in ("app", "core", "scripts")
             for p in (ROOT / root).rglob("*.py")]
    for path in files:
        if path.name == "features.py" and path.parent.name == "core":
            continue
        text = read(path)
        for token in owners:
            assert token not in text, "%s 重复实现了 %s" % (path.name, token)
    canonical = read(ROOT / "core" / "features.py")
    for token in owners:
        assert token in canonical, canonical


def test_http_scaffolding_single_source():
    """错误响应与参数解析只在 responses.py / params.py 定义（D35）。"""
    for path in SOURCES:
        text = read(path)
        if path.name != "responses.py":
            assert "jsonify(error=" not in text, "%s 直接拼了错误响应" % path.name
        if path.name != "params.py":
            assert "def positive_int(" not in text, "%s 重复实现了 positive_int" % path.name
            assert "def _positive_int(" not in text, "%s 重复实现了 _positive_int" % path.name

    responses = read(ROOT / "app" / "responses.py")
    for helper in ("db_unavailable", "invalid_user_id", "user_not_found", "forbidden"):
        assert "def %s(" % helper in responses, helper
    assert "def positive_int(" in read(ROOT / "app" / "params.py")
