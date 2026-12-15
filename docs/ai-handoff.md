# 换 AI 对话交接文档（ai-handoff）

> 更新：2026-12-14 23:55 · 写给**下一个接手的 AI**，也写给几个月后的自己。
> 读完这份 + 跑一次测试，就能接着干活，不需要翻历史聊天记录。
> **当前待办认领看 `docs/todo.md`**；规则细节见 `docs/decisions.md`（D1–D37 唯一权威）。

---

## 0. 三十秒上手

```powershell
# 解释器固定，勿用系统 Python
& "D:\anaconda3\envs\python382-web-flask\python.exe" -m pytest -q      # 期望 155 passed
& "D:\anaconda3\envs\python382-web-flask\python.exe" run.py            # http://127.0.0.1:5000
```

- 状态：功能全通、测试全绿、页面已人工验收（含趋势/归因/管理员页，2026-12-14 亲验通过）。
- 剩余工作：**无**，代码层面已无必做项，交接范围只到代码与文档。
- 第一件事：`pytest -q`。红了先看 `tests/test_doc_rules.py`，那条文件是全部硬规则的自动化版本。

---

## 1. 项目背景与目标

本科毕业设计：**企业用电负荷时序预测分析系统**（MVP）。用天池 2015 年企业用电数据，
做「概览 → 趋势 → 统计 → 7 天预测 → 归因 → 规则建议 → 数据接入/管理」的完整闭环。
任务书原始关键技术写的是 Streamlit，本项目改用 Flask + ECharts，理由写在 README「技术选型说明」，
不构成偏离（决策 D4）。

优化阶段的 5 个目标与实际达成度——**这张表要如实面对，别美化**：

| # | 原目标 | 达成 | 证据 |
|---|---|---|---|
| 1 | 运行效率提升 50 倍以上 | **达成** | overview 915ms→1.3ms、admin/enterprises 386→2.0ms、advice 420→1.4ms、explain 407→1.3ms；冷启动首次仍有 0.2~0.8s 全表扫描 |
| 2 | 代码减半且不删功能 | **未达成** | 净减约 4%（9171→8983 行）。体检报告里「可砍 31.5%」是 grep 相似行的高估，真实可去重上限约 450 行（≈5%），减半只能靠删功能 |
| 3 | 交接文档规则能用测试替换就替换 | **达成** | `test_doc_rules.py` 23 条；`handoff.md` 366→113 行，只留测不出来的部分 |
| 4 | 美化界面、不能有 AI 味 | **达成** | 纸质台账版式（米白纸面/发丝线/宋体标题/等宽读数/朱红印章），去掉渐变、圆角卡片、外阴影 |
| 5 | 优化预测模型 | **部分达成** | WAPE 17.3290% < 季节朴素 18.9030%（赢 1.57 点）；但 **sMAPE 51.38% 明显输给朴素 33.82%**，必须如实说明，别只报 WAPE |

---

## 2. 技术栈与环境

| 层 | 选型 |
|---|---|
| 运行时 | Windows + Python 3.8（conda env `python382-web-flask`，路径见上，**固定**） |
| Web | Flask 3.0 蓝图 + Jinja2 模板 + 原生 JS（无框架、无构建） |
| 图表 | ECharts 本地 `app/static/vendor/echarts.min.js`（禁 CDN） |
| 样式 | 唯一 `app/static/css/app.css`（900 行，`:root` 令牌） |
| 数据 | MySQL 8.0，库 `power_mvp`，utf8mb4，会话时区 `+08:00`，PyMySQL 参数化查询 |
| 模型 | LightGBM 4.6 全局单步模型 + 7 步递归；SHAP 归因；`models/*.joblib` |
| 测试 | pytest 8.3，155 条，约 18s（真连 MySQL，不是 mock） |

代码规模（当前）：`app`+`core` 3890 · `scripts` 1355 · 模板 2701（16 个文件=15 页+`base`）·
`app.css` 900 · `app.js` 137 ≈ **8983 行**。

---

## 3. 数据情况

| 项 | 值 |
|---|---|
| 原始表 | `power_raw` 885468 行（**只读**，只用于治理校验） |
| 清洗表 | `power_clean` 882560 行，主键 `(user_id, record_date)`，业务只读这一张 |
| 企业数 | 1454 |
| 日期范围 | 2015-01-03 ~ 2016-08-31（以 `MAX(record_date)` 回推 30 天，见 D14） |
| 清洗规则 | 去空、`<=0`、`>=1e7`、每企业前 2 个冷启动日丢弃（D8/D11） |
| 训练/验证 | 训练截止 2016-05-31，验证 2016-06-01~06-28，**禁随机切分**（D6） |
| 回测 | 9 窗口（2016-06-29 起每周），主区间 06-29~08-30，08-31 单列 h=1，seed=42（D17） |

**本轮所有优化都没有改数据库**：0 个 DDL、0 个索引、0 个汇总表 —— 这是刻意的，可对外直接说明
「性能提升完全靠应用层查询重写 + 缓存 + 解释器复用」。

---

## 4. 已完成工作（按阶段）

### 阶段一 · 只读体检（未改项目文件）
外部探针实测推翻了 3 个直觉判断，这决定了后面所有方案：

- MySQL 握手 1.8ms → **连接池不是瓶颈**，整个方案里关于连接池的部分作废。
- 真瓶颈：`COUNT(DISTINCT user_id)` 全表扫描 698ms、近 30 天 `SUM` 415ms、
  每请求重建 `TreeExplainer` 351ms、概览派生表 88 万行。
- 该库上全表 `GROUP BY` 慢到 113 秒 → 任何"先聚合再 join"的写法都要实测后才敢上。
- 模型侧：log 目标变换反而更差（27.14% vs 21.62%），已放弃；
  单步模型本来赢朴素（14.57% vs 15.99%），21.62% 是**递归 7 步漂移**造成的。

### 阶段二 · 性能（P1）
- 新增 `app/cache.py`：单进程 TTL 30s 读缓存，`app.testing=True` 自动穿透，写操作统一
  `db.invalidate_data()` 失效。
- `core/explain.py`：`TreeExplainer` 按模型实例只建一次。
- `app/db.py`：概览的 `COUNT(DISTINCT)` 改成 `GROUP BY` 子查询（602→205ms）；`MIN/MAX` 走索引；
  两个 `SUM` 合并成一次扫描。（试过把概览合成单条 SQL，子查询被重复求值反而更慢，已回退。）
- 账号状态查询（`auth_service` / `permissions` / `__init__`）接入缓存，去掉每请求多查一次账号。

### 阶段三 · 模型（P3）
- 只在**输出层**做组合：`w(h)=max(0.25, 1-0.25×(h-1))`，`预测 = w×模型单步 + (1-w)×上周同日`，
  h=1 即纯模型；递归回填的仍是模型原始值，不是组合值（D30）。
- `scripts/backtest.py` 与 `forecast_service.py` 同名同值，回测与线上同口径（有测试锁）。
- 全量结果（1454 家 / 91602 点）：WAPE **17.3290%** vs 朴素 18.9030%；MAE 511.6410；
  RMSE 8193.5692；sMAPE **51.3799%** vs 朴素 33.8205%；逐窗口 6/9 更优
  （07-13、07-20、07-27 略差）。
- 纯模型对照行 `lightgbm_pure` 保留（common 样本 WAPE 21.62→18.79），证明只动了输出层。

### 阶段四 · 界面 + 规则转测试（P4）
- `app.css` 全量重写（906→900 行）：纸质台账风，去掉渐变/圆角/阴影，统一 ECharts 配色
  （`#7A6F5E` 轴、`#E6DECD` 网格、`#2E4A63` 钢蓝、`#A33A2C` 朱红、`#3C6B4E` 谷值）。
- `base.html` 重写，导航保持 `href="/x" class="{{ 'active' if ... }}"` 原写法（测试锁定）。
- 修掉两个真实缺陷：`advice_service` 没返回 `peak/trough` 导致建议页峰谷日恒显示「—」；
  建议页空态判断写反。
- 新增 `tests/test_doc_rules.py`（当时 22 条），把交接文档能自动验证的规则全部变成断言。
- 图表统一只从 `docs/figures` 经 `pages.figure` 提供。

### 阶段五 · 删死模板（P5）
- 删 `app/templates/index.html`、`coming_soon.html`（先备份到会话目录并核对 MD5），
  连带删 `app.css` 里只有它们用的 4 条规则。
- 当前 `templates/` 16 个文件全部有路由或 `{% extends %}` 引用（D32）。

### 阶段六 · 代码精简（P6，本轮）
1. **特征工程 5 处→1 处**（D33）：`core/features.py` 成唯一实现，删掉 `train_forecast` 的
   `build_features`、`backtest` 的 `add_features`、`forecast_service` 的 `_calendar_features`
   与手工行。`make_row` 的 std 改用 `statistics.stdev(ddof=1)`，不再为每行建 `pd.Series`。
   校验：300 家 / 182098 行逐值对比一致，单条最大差 5.7e-14；全量回测数字一位不差。
2. **内联 JS 骨架抽为 `app/static/js/app.js`**（D34）：`Ledger` 提供 `byId/fmt/blank/getJson/
   view/option/alias`，已迁移 trend/forecast/stats/explain/advice/dashboard；模板净减 166 行。
3. **错误响应与参数解析收口**（D35）：新增 `app/responses.py`（`failure` + `db_unavailable`
   / `invalid_user_id` / `user_not_found` / `forbidden` / `unauthorized` / `batch_not_found`）
   和 `app/params.py`（`positive_int` / `user_id_param` / `date_value` / `date_range`）；
   api 290→184、admin 243→195、enterprise 406→309、permissions 128→99，净减 188 行。
   错误码、文案、状态码逐字未变（已实跑 14 条错误路径核对）。

---

## 5. 当前状态快照

| 指标 | 值 |
|---|---|
| 测试 | **155 passed / 18s**（原 131 条 → 154 → 155；断言一条未改，只新增） |
| 代码量 | 8983 行（app+core 3890、scripts 1355、模板 2701、css 900、js 137） |
| 数据库 | 0 DDL、0 结构变更、无新增索引 |
| 回测 | WAPE 17.3290% / MAE 511.6410 / RMSE 8193.5692 / sMAPE 51.3799% |
| 性能 | 四个热接口 1.3~2.0ms（冷启动首次 0.2~0.8s） |
| 页面 | 15 个页面全部可访问，三态（加载/空/失败）齐全，已人工验收 |
| 决策 | D1–D35，`docs/decisions.md` 为唯一权威 |

---

## 6. 核心决策与约束

### 6.1 用户协作硬约束（**优先于任何技术偏好**）

1. **完全不碰 Git**：不初始化、不执行任何 `git` 命令、不 commit、不 push。
2. **要改数据库（结构或数据）必须先说明**，得到同意才动。
3. **有更好的做法先征求意见**，不要擅自换方案。
4. **测试只许加、不许改已有断言**；断言红了说明行为真的变了。
5. 解释器固定 `D:\anaconda3\envs\python382-web-flask\python.exe`。
6. **不伪造数据/指标**：页面与文档里的数字必须由 `scripts/backtest.py` 重跑得到。
7. 密码只在 `.env`，代码与文档都是环境变量读取，任何地方不出现明文。

### 6.2 关键口径（改代码前必看）

| 项 | 口径 | 出处 |
|---|---|---|
| 数据源 | 业务只读 `power_clean`；`power_raw` 只读 | D13 |
| 清洗 | 去空、`<=0`、`>=1e7`、每企业前 2 个冷启动日 | D8/D11 |
| 训练 | 截止 2016-05-31；禁随机切分 | D6 |
| 回测 | 9 窗口、seed 42、08-31 单列 h=1 | D17 |
| 主指标 | WAPE 为主；sMAPE/MAE/RMSE 为辅；MAPE 不作主结论 | D16 |
| 预测输出 | `w(h)×模型 + (1-w(h))×上周同日`，`w=max(0.25, 1-0.25(h-1))` | D30 |
| 递归 | 单步模型递归 7 次，回填模型原始值 | D5/D30 |
| 历史窗口 | 最近 60 天；不足 14 天返回 422 | D15 |
| 缓存 | 进程内 TTL 30s，写即失效，**仅单进程**（多 worker 要换 Redis） | D30 |
| 权限 | 企业锁本企业；管理员可切 `user_id`；`/admin/*` 仅管理员 | D23/D25 |
| SHAP | 只解释时间/滞后/滚动特征，不做依赖图 | D18 |
| 建议 | 固定阈值模板（峰谷 1.5/0.5 倍、环比 ±20%/50%、连续下降 3 点） | D29 |

关键常量：`forecast_service.py` 的 `HORIZON=7`、`MIN_HISTORY=14`、`HISTORY_DAYS=60`、
`BLEND_STEP=0.25`、`BLEND_FLOOR=0.25`；`db.py` 的 `CACHE_TTL_SECONDS=30`（用户 2026-12-14
明确决定**不调大**，别再提议）。

### 6.3 单一实现约束（都有测试拦着，改前先看）

| 内容 | 唯一允许位置 | 测试 |
|---|---|---|
| 特征列/`add_features`/`make_row` | `core/features.py` | `test_feature_engineering_single_source` |
| `jsonify(error=...)` 错误体 | `app/responses.py` | `test_http_scaffolding_single_source` |
| `positive_int` 参数解析 | `app/params.py` | 同上 |
| 图表图片 | `docs/figures/` | `test_figures_single_source` |
| 样式 | `app/static/css/app.css` | `test_single_stylesheet_no_framework` |
| 组合权重 | `forecast_service.py` × `scripts/backtest.py` 同值 | `test_blend_weight_schedule_in_sync` |

---

## 7. 已知风险与必须诚实面对的点

1. **sMAPE 输给季节朴素**（51.38% vs 33.82%）：模型在低负荷企业上系统性偏保守。
   只报 WAPE 不说这一点与原因，一问就穿。
2. **3/9 窗口变差**（07-13、07-20、07-27）：组合权重靠前的窗口收益有限。
3. **代码减半未达成**：真实可去重上限约 450 行（≈5%），不是 31.5% 也不是 50%。
4. 冷启动仍有一次 0.2~0.8s 全表扫描（缓存过期后第一次请求）。
5. 读缓存是单进程内存：换 gunicorn 多 worker 会读到旧值。
6. 规则建议是固定阈值模板，不是个性化模型。
7. 既有只读 API 仍未鉴权（D21 契约遗留）；新写/管理/建议 API 已鉴权。
8. 导入提交后 `power_import_staging` 不自动清理，长期运行需归档。

---

## 7.5 常见改动的入口（原 handoff §5 并入）

- **加页面**：`app/blueprints/pages.py` 加路由 → `templates/` 继承 `base.html` → 在 `base.html`
  导航加链接（保持 `href="/xxx" class="{{ 'active' if ... }}"` 写法）→ 页面必须有错误态与加载/空态。
- **加接口**：`app/blueprints/api.py` + 对应 service；既有只读 API 不改字段名与参数；错误分支只用
  `app/responses.py` 的 helper，参数解析只用 `app/params.py`。
- **改模型 / 回测**：只改 `app/forecast_service.py` 不够，必须同步 `scripts/backtest.py`，再跑
  `scripts/backtest.py` 重生成 `docs/backtest_results.*` 与 `docs/figures/*.png`；纯模型对照行
  （`lightgbm_pure`）必须保留，用来证明只动了输出层。
- **改样式**：只改 `app.css`，颜色与间距走 `:root` 令牌；图表配色改模板/`app.js` 里的常量，
  不要换 data 映射或请求参数。
- **改数据写入**：写完调用 `db.invalidate_data()`；导入 / CRUD 的审计不能少。
- **生效方式**：改模板必须重启 Flask；只改 `app.css` 时浏览器 Ctrl+F5 即可。

---

## 8. 下一步计划

**无必做项**：代码、页面、文档均已交付并人工验收；后续只做用户点名的改动（见 `docs/todo.md` §1）。

- 已放弃：代码瘦身（含分页骨架合并）——真实可去重上限约 450 行 ≈5%，收益与验收成本不匹配。
- 已否决：`CACHE_TTL_SECONDS` 调大。
- 禁止：加索引 / 改表结构 / 引入新框架 / `git`（见 §6.1）。

---

## 9. 哪些文档可以一并交给新对话

**必读（4 份，够开工）**

| 文件 | 作用 |
|---|---|
| `docs/todo.md` | 待办清单：先看它，认领任务、避开已否决项 |
| `docs/ai-handoff.md` | 本文：全貌 + 阶段记录 + 约束 + 风险 |
| `docs/decisions.md` | D1–D37 口径唯一权威，有冲突以它为准 |
| `README.md` | 功能、环境、路由、页面、Demo 步骤 |

**按需查（不必一上来就读）**

| 文件 | 什么时候看 |
|---|---|
| `docs/handoff.docx` | Word 版交接文档（内容与本文一致、更精简），对外发送用；旧 `handoff.md` 已被它取代 |
| `docs/backtest_results.md` / `.json` | 核对指标、追查某窗口误差时（脚本生成，别手改） |
| `docs/segment_wape.md` | 分档误差讨论 |
| `docs/acceptance.md` | 任务书 16 模块验收对照 |
| `docs/MVP_stage1_analysis.md`、`MVP_stage2_design.md` | 任务书原文与设计阶段材料 |
| `docs/figures/*.png` | 图表（唯一来源） |
| `tests/test_doc_rules.py` | 想知道「哪条规则不许破」时，看文件头的规则↔测试对照表 |

**不要交 / 不必交**

- `.env`：含数据库密码，任何情况下不外传。
- `tianchi_power.csv`（约 100MB）：项目内已有，交接时不必单独传。
- `E:/毕设学校材料/`：学校的中期检查表、过程检查记录表与任务书，**已移出项目**（D40），与本项目代码无关，别当项目上下文喂给 AI。
- `.idea/`、`.trae/`、`__pycache__/`、`.pytest_cache/`：IDE 与缓存目录。

**新对话的第一句话建议这样写**（可直接复制）：

> 项目在 `E:/project`，先读 `docs/todo.md` 和 `docs/ai-handoff.md`，
> 再跑 `& "D:\anaconda3\envs\python382-web-flask\python.exe" -m pytest -q` 确认 155 passed。
> 硬约束：不碰 git、改数据库先说明、有更好方案先问我、测试只许加不许改断言。
> 当前任务是：<你的任务>。
