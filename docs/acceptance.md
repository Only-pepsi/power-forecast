# 验收对照

## 1. 任务书 16 模块

| # | 任务书模块 | 状态 | MVP 落地与证据 |
|---|---|---|---|
| 1 | 用户注册与登录 | 已实现 | `/login`、`/register`、`/logout`、Flask session；`admin`/`enterprise` 角色；禁用账号登录 403 |
| 2 | 企业用能档案 | 已实现 | `enterprise_profile` 7 字段、完整度提示、信用代码唯一、行业 datalist；`/profile` |
| 3 | 多源数据接入 | 已实现 | CSV/XLSX 先预览后提交、批次历史、单条增删改、`power_change_audit` 审计；`/data` |
| 4 | 数据概览看板 | 已实现 | `/dashboard`、`/api/overview`；无告警数 |
| 5 | 负荷趋势分析 | 部分实现 | `/trend` 日/月；无周/年/多企业对比 |
| 6 | 多步负荷预测 | 部分实现 | `/forecast` 7 天递归点预测；无置信区间 |
| 7 | 预测误差回溯 | 已实现 | `/backtest`、`docs/backtest_results.md`；WAPE/sMAPE/MAE/RMSE + 分步误差 |
| 8 | 可解释归因 | 部分实现 | `/explain` SHAP top 特征/瀑布图；无依赖图 |
| 9 | 负荷异动预警 | 暂缓 | 未做阈值预警与站内消息 |
| 10 | 统计汇总分析 | 已实现 | `/stats`、`/api/stats`：AVG/MIN/MAX/STDDEV + 峰谷日期 + 等长区间环比；日柱状图峰谷高亮 |
| 11 | 用能决策建议 | 已实现（模板版） | `/advice`、`/api/advice`：峰谷、环比、连续下降、SHAP Top 特征模板文本；不引入新模型，见 D29 |
| 12 | 个人中心 | 暂缓 | 未做改密/预警偏好 |
| 13 | 企业用户管理 | 部分实现 | `/admin/users` 账号列表、角色/绑定企业、禁用/启用；不含改密/改角色/删除 |
| 14 | 数据管理 | 已实现 | 导入与校验、预览/提交、单条 CRUD、审计；管理员可查看全部批次 |
| 15 | 模型训练与版本管理 | 部分实现 | `scripts/train_forecast.py`、`models/*.joblib`、回测指标；无页面触发/版本回滚 |
| 16 | 系统管理 | 部分实现 | `/admin/audit` 按企业/动作/来源/日期查询变更；无备份恢复/菜单权限配置 |

统计：已实现 8 项、部分实现 6 项、暂缓 2 项。

## 2. MVP 验收表 #1–#16

| # | 验收项 | 状态 | 证据 |
|---|---|---|---|
| 1 | MySQL 可连接 | 已实现 | `/db-health` 返回 VERSION/字符集/时区；pytest `test_db_health` |
| 2 | 原始表口径 | 已实现 | `power_raw=885468`，日期 2015-01-01~2016-08-31 |
| 3 | 清洗表口径 | 已实现 | `power_clean=882560`，日期 2015-01-03~2016-08-31 |
| 4 | 清洗表唯一性 | 已实现 | `(user_id, record_date)` 重复 0 |
| 5 | 原始文件不变 | 已实现 | MD5 `AF664AA8A61EF69D53A90EC076D99DDA` |
| 6 | 概览 | 已实现 | `/api/overview`：1454 家、总量 2,313,891,769、最近 30 天 2016-08-02~08-31 |
| 7 | 趋势 | 已实现 | `/api/trend?user_id=1&granularity=day`；2015-01-03=3418 kWh |
| 8 | 预测 | 已实现 | `/api/forecast?user_id=1`：7 个连续日期、无空值 |
| 9 | 回测主指标 | 已实现 | 06-29~08-30 共 63 天；WAPE/sMAPE/MAE/RMSE，两次重跑差异 0.0 |
| 10 | 补充指标 | 已实现 | 08-31 单独 h=1：WAPE/sMAPE/MAE/RMSE，未混入主表 |
| 11 | 对比图 | 已实现 | `/backtest` 展示 4 模型 WAPE 柱状图与分步曲线 |
| 12 | 归因 | 已实现 | `/api/explain?user_id=1&base_date=2016-08-31`；10 个特征 + 瀑布图 |
| 13 | 依赖合规 | 已实现 | `requirements.txt` 无 Streamlit/Hadoop/Spark |
| 14 | 性能 | 已实现 | 概览约 1.07s、趋势 <30ms、预测冷启动 54ms/热 21–32ms，均 <3s |
| 15 | 统计汇总 | 已实现 | `/api/stats?user_id=1`：30 天 14,155 kWh、日均 471.83、标准差 127.49、峰 2016-08-16=620、谷 2016-08-28=139；pytest `test_stats.py` 10 条 |
| 16 | 账号与审计 | 已实现 | `/admin/users` 禁用/启用；`/admin/audit` 筛选与分页；pytest `test_admin_users.py`、`test_admin_audit.py` |

## 3. 剩余最小方案

注册登录、企业档案、数据接入、管理员账号与审计、统计汇总、规则建议均已实现（模块 1、2、3、10、11、13、14、16）。剩余可选功能如下。

### 3.1 统计汇总（已完成，口径见 D22）
- 接口：`GET /api/stats?user_id=&start=&end=`；SQL 聚合 `AVG/MIN/MAX/STDDEV`、峰谷日期、等长区间环比。
- 页面：`/stats` 指标卡 + 日用电量柱状图（峰谷高亮）+ 环比表；数据源 `power_clean`。
- 证据：验收 #15；`tests/test_stats.py` 10 条。

### 3.2 规则型建议（已完成模板版，口径见 D29）
- 接口：`GET /api/advice?user_id=&start=&end=`；页面：`/advice`。
- 规则：峰值 ≥1.5 倍均值、谷值 ≤0.5 倍均值、环比 ±20%/±50%、末尾连续下降 ≥3 点、SHAP Top 5。
- 证据：验收 #11；`tests/test_advice.py` 6 条；不引入新模型，不自动执行操作。

### 3.3 管理员账号与审计（已完成，口径见 D27/D28）
- 账号：`/admin/users` + `GET /api/admin/users`、`PUT /api/admin/users/<id>/status`；不能禁用自己/最后一个管理员。
- 审计：`/admin/audit` + `GET /api/admin/audit`；按企业、动作、来源、操作日期筛选。
- 证据：验收 #16；`tests/test_admin_users.py`、`tests/test_admin_audit.py`。

降级项细节见 `docs/MVP_stage2_design.md` 第 5 节，不重复展开。
