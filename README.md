# 企业用电负荷时序预测分析系统（MVP）

本科毕业设计 MVP。后端 Flask，前端 ECharts，数据存 MySQL，模型为 LightGBM 全局单步递归预测，归因用 SHAP。

> 仓库地址：https://github.com/Only-pepsi/power-forecast

## 已实现功能

- 账号：注册、登录、退出，`admin` / `enterprise` 角色，禁用账号拦截
- 企业档案：7 字段档案、完整度提示、统一社会信用代码唯一、行业常用项提示
- 数据接入：CSV/XLSX 先预览后提交、批次历史、单条增删改、变更审计
- 管理员：企业档案、账号禁用/启用、导入批次、审计日志
- 数据概览：企业数、总电量、日期范围、最近 30 天电量
- 负荷趋势：单企业日/月 kWh 曲线
- 7 天预测：最近 60 天历史 + 递归 7 天预测，模型与训练截止日可见
- 回测：9 窗口、4 模型（均值/季节朴素/SARIMAX 100 家/LightGBM）、WAPE/sMAPE/MAE/RMSE、分步误差、分档 WAPE
- 预测归因：SHAP top 特征、条形图、示例瀑布图
- 统计汇总：区间 AVG/MIN/MAX/STDDEV、峰谷、环比、日柱状图
- 规则建议：峰谷异常、环比突变、连续下降、SHAP Top 特征模板文本
- 数据层：原始表与清洗表分离，MySQL 参数化查询

## 目录结构

```
app/                  Flask 应用
  blueprints/         页面与 API 蓝图（含 auth）
  templates/          页面模板（base 统一导航、login）
  static/css/app.css  全局样式与设计令牌（唯一 CSS）
  static/vendor/      ECharts 本地文件
  config.py           环境变量配置
  db.py               数据访问层
  auth_service.py     注册、登录与账号状态
  profile_service.py  企业档案校验与完整度
  import_service.py   CSV/XLSX 导入解析与预览
  power_service.py    单条用电记录校验与 CRUD
  forecast_service.py 预测服务
  explain_service.py  SHAP 服务
core/                 特征与 SHAP 公共逻辑
scripts/              训练、回测、分档、导入、SHAP 生成、管理员初始化
scripts/sql/          建库/建表/建号/导入/账号/档案/审计 SQL
tests/                pytest
models/               joblib 模型与元数据
docs/                 设计、决策、回测、验收文档
```

## 环境

- Windows，Python 3.8：`D:\anaconda3\envs\python382-web-flask`
- MySQL 8.0，库 `power_mvp`
- PyCharm 解释器必须选本地 `python382-web-flask`（`D:\anaconda3\envs\python382-web-flask\python.exe`）；勿用系统 Python（NumPy 冲突）或远程 hadoop 解释器（连 192.168.22.3 超时）
- 依赖安装：

```powershell
& "D:\anaconda3\envs\python382-web-flask\python.exe" -m pip install -r requirements.txt
```

- 分析日期窗口：`.env` 的 `ANALYSIS_START_DATE` / `ANALYSIS_END_DATE`，默认 `2015-01-03` / `2016-08-31`；修改后重启 Flask。

## 数据初始化

1. 按顺序执行 `scripts/sql/001_create_database.sql` 到 `009_import_audit.sql`；脚本可重复执行。
2. 写入清洗表：

```powershell
& "D:\anaconda3\envs\python382-web-flask\python.exe" scripts/import_clean.py
```

3. 初始化/重置管理员账号（交互输入密码，不落盘）：

```powershell
& "D:\anaconda3\envs\python382-web-flask\python.exe" scripts/init_admin.py
```

连接参数由环境变量提供，本文档不记录具体值。原始 CSV 不覆盖；导入后可用 `SELECT COUNT(*)` 校验 `power_raw=885468`、`power_clean=882560`。

## 启动与访问

```powershell
& "D:\anaconda3\envs\python382-web-flask\python.exe" -m flask --app run run --host 127.0.0.1 --port 5000
```

- 首页：http://127.0.0.1:5000/（未登录到登录页，已登录到概览）
- 登录/注册：http://127.0.0.1:5000/login、`/register`
- 概览：http://127.0.0.1:5000/dashboard
- 趋势：http://127.0.0.1:5000/trend
- 预测：http://127.0.0.1:5000/forecast
- 回测：http://127.0.0.1:5000/backtest
- 归因：http://127.0.0.1:5000/explain
- 统计：http://127.0.0.1:5000/stats
- 规则建议：http://127.0.0.1:5000/advice
- 企业档案/数据：`/profile`、`/data`
- 管理员：`/admin/enterprises`、`/admin/users`、`/admin/imports`、`/admin/audit`
- 健康检查：http://127.0.0.1:5000/health、`/db-health`

## 页面清单

| 页面 | 内容 | 数据源 |
|---|---|---|
| `/login`、`/register` | 登录、企业注册 | `users`、`enterprise_profile` |
| `/dashboard` | 概览卡片 | `/api/overview`（管理员）或 `/api/enterprise/overview`（企业） |
| `/trend` | 日/月折线图、企业别名 | `/api/trend`、`/api/profile` |
| `/forecast` | 历史 + 7 天预测、预测表、企业别名 | `/api/forecast`、`/api/profile` |
| `/backtest` | 汇总表、分步图、分档图 | `docs/backtest_results.json` |
| `/explain` | SHAP 条形图、表格、瀑布图 | `/api/explain` |
| `/stats` | 区间统计卡、日用电量柱状图（峰谷高亮）、环比表 | `/api/stats` |
| `/advice` | 峰谷/环比/连续下降/SHAP Top 特征模板建议 | `/api/advice` |
| `/profile` | 企业档案 7 字段、完整度 | `/api/enterprise/profile` |
| `/data` | 导入预览/提交、批次历史、单条增删改、记录列表 | `/api/enterprise/import/*`、`/api/enterprise/power` |
| `/admin/enterprises` | 企业档案列表与编辑 | `/api/admin/enterprises` |
| `/admin/users` | 账号列表、禁用/启用 | `/api/admin/users` |
| `/admin/imports` | 全部导入批次、错误明细 | `/api/admin/imports` |
| `/admin/audit` | 变更审计筛选与分页 | `/api/admin/audit` |

`/dashboard`、`/trend`、`/forecast`、`/backtest`、`/explain`、`/stats`、`/profile`、`/data` 及 `/admin/*` 需登录；管理员页与写 API 需管理员权限。既有只读 API 维持 D21 契约。

## Demo 演示步骤

1. 打开 `/`，用交付说明中的演示账号登录，进入 `/dashboard`。
2. 确认企业数 1454、日期范围 2015-01-03~2016-08-31、最近 30 天区间 2016-08-02~08-31。
3. 打开 `/trend`，user_id=1，日视图，查看 2015-01-03=3418 kWh；输入其他 user_id 时显示别名（如有）。
4. 打开 `/forecast`，user_id=1，查看 2016-09-01~09-07 的 7 个预测值（453、453、430、199、405、514、448）。
5. 打开 `/explain`，user_id=1，base_date=2016-08-31，查看 top 特征与瀑布图。
6. 打开 `/backtest`，查看 4 模型 WAPE、分步误差和分档误差。
7. 打开 `/stats`，user_id=1，默认最近 30 天（2016-08-02~08-31）：总电量 14,155 kWh、日均 471.83、峰 2016-08-16=620、谷 2016-08-28=139，并查看环比表 3 行。
8. 打开 `/advice`，查看峰谷、环比、连续下降与 SHAP Top 特征建议；只读，不触发写入。
9. 企业账号：`/profile` 补全档案，`/data` 上传 CSV 预览→提交，查看批次历史与单条增删改。
10. 管理员：`/admin/users` 禁用/启用账号；`/admin/imports` 查看全部批次；`/admin/audit` 按企业/动作/来源/日期筛选。

## 已实现 / 降级 / 暂缓

**已实现**：注册/登录/多角色、企业档案、CSV/XLSX 导入预览与提交、单条 CRUD 与审计、管理员企业/用户/导入/审计页面、概览、日/月趋势、7 天递归预测、回测与 4 模型对比、分档 WAPE、SHAP 归因、统计汇总、规则建议、MySQL 双表、pytest。

**降级**：无行业/班制/生产状态/节假日外部数据；预测只给点预测，无置信区间；无多企业对比、周/年视图；SHAP 不做依赖图；统计仅单企业、不做自然周/自然月环比；建议为固定阈值模板文本，不是个性化模型；Excel 仅 `.xlsx`；账号管理不含改密/改角色。

**暂缓**：异动预警、模型版本回滚、备份恢复、Hadoop/Spark。

## 技术选型说明

任务书关键技术第 10 条写 Streamlit。本项目采用 Flask + ECharts：
- 需要后端 API、MySQL 持久化、多页面与后续权限扩展，Flask 蓝图更合适；
- ECharts 负责图表，前后端职责清晰；
- 不引入 Streamlit，避免与 Flask 双栈。

## 测试

```powershell
& "D:\anaconda3\envs\python382-web-flask\python.exe" -m pytest -q
```

当前基线 **155 passed**（约 18s）。其中 `tests/test_doc_rules.py` 的 23 条把交接文档里的硬规则
（依赖锁定、禁用技术栈、密码来源、数据口径、权重同步、缓存失效、前端约定、单一实现等）变成断言。

## 文档

- `docs/MVP_stage1_analysis.md`：任务书与数据初探
- `docs/MVP_stage2_design.md`：MVP 范围与验收
- `docs/decisions.md`：D1–D37 决策
- `docs/backtest_results.md`：回测结果
- `docs/figures/`：回测图（唯一来源，页面经 `pages.figure` 读取）
- `docs/segment_wape.md`：分档 WAPE
- `docs/acceptance.md`：任务书 16 模块与验收对照
- `docs/handoff.docx`：交接文档（Word，可直接对外发送；旧 `handoff.md` 已被它取代）
- `docs/ai-handoff.md`：**换 AI 对话时先读这份**——项目全貌、阶段记录、约束、风险
- `docs/todo.md`：读完上一份后按它认领任务——哪些给新 AI、哪些给用户、哪些已否决
