# 接手待办清单（todo）

> 更新：2026-12-15 · 配套 `docs/ai-handoff.md`（全貌）、`docs/decisions.md`（D1–D41 口径，冲突以它为准）。
> 交接范围只到代码与文档；要发给新对话，直接复制 §3 的开场白。

---

## 0. 接手自检（开工前 5 分钟）

```powershell
& "D:\anaconda3\envs\python382-web-flask\python.exe" -m pytest -q   # 期望 155 passed / 约 18~19s
& "D:\anaconda3\envs\python382-web-flask\python.exe" run.py         # http://127.0.0.1:5000
```

| 查什么 | 期望 | 不对怎么办 |
|---|---|---|
| 测试 | **155 passed** | 红了先读 `tests/test_doc_rules.py` 文件头的规则↔测试对照表，别先改代码 |
| 数据库 | **0 DDL**（无索引、无新表） | 有人动过，先查 `db.py` 的 SQL 与 `scripts/sql/` |
| 代码量 | 约 8983 行 | 数量大变说明结构被改过，重读 `ai-handoff.md` §4 阶段六 |

---

## 1. 唯一的任务：按用户点名的改动做代码维护

**代码层面已无必做项**，不主动加功能、不主动改结构。用户提需求时才动，入口见
`ai-handoff.md` **§7.5 常见改动的入口**（加页面 / 加接口 / 改模型 / 改样式 / 改数据写入）。

完成判据：改完 `pytest -q` 仍 155 passed；改模型必须同步 `scripts/backtest.py`，并重生成
`docs/backtest_results.*` 与 `docs/figures/*.png`。

禁区：改样式别动 data 映射与请求参数；慢 SQL 别加索引绕过；测试只许加不许改断言。

---

## 2. 谁都不做（已放弃 / 已实测无效，别重开）

| # | 事项 | 原因 / 实测 |
|---|---|---|
| C1 | **代码瘦身**（减半 / 分页骨架合并） | **用户已放弃**。真实可去重上限约 450 行 ≈5%，体检报告"可砍 2856 行（31.5%）"是 grep 相似行的高估，减半只能删功能 |
| C2 | `CACHE_TTL_SECONDS` 从 30 调大 | **用户已明确否决**，别再建议 |
| C3 | 数据库连接池 | 连接握手实测仅 **1.8ms**，不是瓶颈；瓶颈是 `COUNT(DISTINCT)`/SUM 全表扫描 |
| C4 | log 目标变换 | 实测 **27.14%** 比原 21.62% 更差，已回退 |
| C5 | 把两条 SUM 合并成单条 SQL | 试过，子查询重复求值**更慢**，已回退 |
| C6 | 加索引 / 改表结构、SQLite / Streamlit / Spark / 前端框架 / CDN | 项目硬约束（D21、`test_doc_rules.py` 有断言拦） |
| C7 | 重做界面版式 | 纸质台账版已验收通过，重做＝推翻验收 |

> Git 已授权（D41，2026-12-15）：可 add/commit/push，但**每次操作前先问用户**；忽略清单与仓库地址见 D41 / `ai-handoff.md` §6.1。

---

## 3. 交接材料（3 份）与开场白

| 文件 | 给谁 | 作用 |
|---|---|---|
| `docs/todo.md` | 新对话 AI | 本清单：自检、可做与不做 |
| `docs/ai-handoff.md` | 新对话 AI | 全貌、阶段记录、约束、风险 |
| `docs/handoff.docx` | 人 | 4 页 Word，对外发送用 |

### 发给新对话的开场白（整段复制）

> 项目在 `E:/project`（Flask + MySQL + LightGBM 负荷预测）。先读 `docs/todo.md`、`docs/ai-handoff.md`、`docs/decisions.md`（D1–D41 为准），再跑 `pytest -q` 确认 155 passed（解释器 `D:\anaconda3\envs\python382-web-flask\python.exe`）。硬约束：改库先问我；更好的方案先问；测试只许加不许改断言；指标只由 `scripts/backtest.py` 跑；Git 已授权（D41），提交/推送前先问我。代码瘦身已放弃，其余已否决项见 `docs/todo.md` §2，别重开。当前任务：<填任务>。
