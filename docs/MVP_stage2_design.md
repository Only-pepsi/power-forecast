# 第二阶段设计：MVP、MySQL、预测方案

- 输入：任务书、`tianchi_power.csv`、`e:\lun\P1_data_cleaning.py`、`e:\lun\P2_feature_engineering.py`
- 边界：未改原始 CSV，未写 Flask/模型业务代码
- 标注：【明确】材料/用户答复；【实测】命令输出；【假设】待验证；【决策】见 `docs/decisions.md`

## 0. 三处不一致的核对结论

### 0.1 冷启动阈值：代码事实为 2 天

`P1_data_cleaning.py` 原文：

```
13  COLD_START_DAYS = 2   # 每个企业样本的前 N 天视为冷启动/校准期，剔除
...
32  df = df[df.groupby("user_id")["record_date"].rank("dense") > COLD_START_DAYS]
36  df = df.drop_duplicates(["user_id", "record_date"])
```

- 【实测】对 P1、P2 全文检索 `200`：无匹配。
- 结论：**事实是 2 天**；“200 天”在代码和现有文档中均无依据，不采用。
- 已同步：本文件与验收口径统一写“每企业前 2 个日期”（2,908 行）。

### 0.2 行数口径

| 口径 | 行数 | 说明 |
|---|---|---|
| 原始 CSV `power_raw` | 885,468 | 全量，含表头外全部数据行 |
| 非法值（空/≤0/≥1e7） | 0 | P1 第 26–28 行规则 |
| 冷启动剔除 | 2,908 | 1,454 家 × 前 2 天 |
| 清洗后 `power_clean` | 882,560 | 885,468 − 2,908 |
| `power_clean` 重复键 | 0 | `(user_id, record_date)` |

【决策】保留 `power_raw`（原始全量，含代理主键 id）与 `power_clean`（清洗后，`(user_id, record_date)` 主键）两张表；不合并为一张，避免原始数据被清洗规则不可逆覆盖。

### 0.3 测试期覆盖

- 9 个完整窗口，首日分别为 2016-06-29、07-06、07-13、07-20、07-27、08-03、08-10、08-17、08-24。
- 每个窗口预测首日起连续 7 天（f ~ f+6），训练只用 f 之前的数据。
- 主指标区间：**2016-06-29 ~ 2016-08-30（63 天）**。
- 2016-08-31 用截至 08-30 的数据单独做 h=1 预测，作为补充项，不计入主指标。

## 1. 修订后的 MVP 范围与验收

### 1.1 范围

保留：登录、用能档案（user_id/别名）、CSV 导入、概览看板、趋势分析、7 天递归多步预测、误差回溯、SHAP 归因（简化）、统计汇总、规则型建议。
暂缓：企业用户管理、系统管理、模型版本回滚、站内消息推送、SHAP 依赖图、预测置信区间。
技术：Flask + ECharts + MySQL 8.0 + pandas/scikit-learn/LightGBM + statsmodels + SHAP；不引入 Streamlit/Hadoop/Spark。

### 1.2 验收标准

| # | 验收项 | 判定方法 | 通过标准 |
|---|---|---|---|
| 1 | MySQL 可连接 | 应用账号执行 `SELECT 1` | 成功；库/表字符集 utf8mb4、排序 utf8mb4_0900_ai_ci |
| 2 | 原始表口径 | `SELECT COUNT(*) FROM power_raw` | 885,468 行；日期 2015-01-01~2016-08-31 |
| 3 | 清洗表口径 | `SELECT COUNT(*) FROM power_clean` | 882,560 行；日期 2015-01-03~2016-08-31 |
| 4 | 清洗表唯一性 | 分组计数查重 | `(user_id, record_date)` 重复 0 |
| 5 | 原始文件不变 | 运行前后 MD5 | 均为 AF664AA8A61EF69D53A90EC076D99DDA |
| 6 | 概览 | 调用概览接口 | 读 power_clean：1,454 家企业；2015-01-03~2016-08-31 |
| 7 | 趋势 | user_id=1 日/月视图 | 图表与 power_clean 抽样一致（2015-01-03=3418 kWh；2015-01-01 仅存在于 power_raw，不作趋势页断言） |
| 8 | 预测 | 调用预测接口 | 连续 7 个日期、kWh 数值、无空值 |
| 9 | 回测主指标 | 固定切分/种子重跑 | 06-29~08-30 共 63 天；WAPE/sMAPE/MAE/RMSE 可复现（≤1e-6），主指标 WAPE |
| 10 | 补充指标 | 重跑 08-31 单点 | 单独报告 h=1 的 WAPE/sMAPE/MAE/RMSE，不混入主表 |
| 11 | 对比图 | 打开回测页 | 展示 4 条模型对比曲线/柱状图 |
| 12 | 归因 | 单企业单日 | 返回特征重要性（仅时间/滞后/滚动） |
| 13 | 依赖合规 | 检查 requirements | 无 Streamlit/Hadoop/Spark；有 PyMySQL、statsmodels、LightGBM、shap |
| 14 | 性能 | 首页/趋势/预测接口 | 本机单次 <3 秒（预聚合+缓存后） |

## 2. MySQL 环境与连接

### 2.1 实测

```
MySQL80 服务 Running；3306 LISTENING（PID 7920）
mysqld: C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqld.exe
my.ini: C:\ProgramData\MySQL\MySQL Server 8.0\my.ini（port=3306）
客户端: Ver 8.0.21
默认 server charset/collation: utf8mb4 / utf8mb4_0900_ai_ci
默认 time_zone: SYSTEM；NOW(): 2026-12-09 17:05:40
```

root 认证通过（密码仅经 `MYSQL_PWD` 环境变量传入，未写入任何文件），已建库建号。

### 2.2 已创建对象

- 库：`power_mvp`，utf8mb4 / utf8mb4_0900_ai_ci
- 账号：`power_app`@`localhost`、`power_app`@`127.0.0.1`
- 密码：按 D12 固定密码，仅从项目根 `.env` 读取；本文件与任何 SQL 均无明文
- 应用连接串只从环境变量拼装：
  `mysql+pymysql://${DB_USER}:${DB_PASSWORD}@${DB_HOST}:${DB_PORT}/${DB_NAME}?charset=utf8mb4`
- 时区：连接时执行 `SET time_zone='+08:00'`（PyMySQL `init_command` 或 SQLAlchemy connect_args）
- root 只用于建库/建号/DDL；应用使用 `power_app`

### 2.3 脚本（`scripts/sql/`，均可重复执行，无明文密码）

| 文件 | 作用 |
|---|---|
| `001_create_database.sql` | 建库，IF NOT EXISTS |
| `002_create_tables.sql` | 建 `power_raw`、`power_clean`，IF NOT EXISTS |
| `003_create_app_user.sql` | 从会话变量 `@app_password` 注入密码，建号/改密/授权 |
| `004_load_raw.sql` | 原始 CSV 全量导入 `power_raw` |

### 2.4 连接验证输出

```
8.0.21  utf8mb4  utf8mb4_0900_ai_ci  +08:00  2026-12-09 17:07:11
```

列顺序：VERSION / @@character_set_database / @@collation_database / @@time_zone / NOW()。
表级排序规则实测：`power_raw`、`power_clean` 均为 `utf8mb4_0900_ai_ci`。

## 3. 导入实测

### 3.1 原始表

- `local_infile` 原为 OFF，导入时临时 `SET GLOBAL local_infile=ON`，导入后已恢复 OFF。
- 可复现命令（在项目根目录执行，root 密码走 `MYSQL_PWD`，不写文件）：
  `mysql -u root -e "SET GLOBAL local_infile=ON;"`
  `mysql -u power_app ... --local-infile -e "source scripts/sql/004_load_raw.sql"`
  `mysql -u root -e "SET GLOBAL local_infile=OFF;"`
- 结果：885,468 行；2015-01-01~2016-08-31；`SUM(power_consumption)=2,319,950,555`

### 3.2 清洗表

规则严格按 P1：日期解析排序 → 去空 → `<=0` → `>=1e7` → 每企业前 2 个日期 → 去重。
可复现命令：`python scripts/import_clean.py`（读取 `.env`，PyMySQL 每批 10,000 行写入）。最近一次实测 72.23 秒。

结果：

```
db_clean: (882560, 2015-01-03, 2016-08-31, 2313891769)
db_clean_duplicates: 0
```

与 pandas 侧 `clean sum = 2313891769` 完全一致。

### 3.3 校验 SQL

```sql
SELECT 'raw', COUNT(*) FROM power_raw
UNION ALL SELECT 'clean', COUNT(*) FROM power_clean;

SELECT COUNT(*) FROM (
  SELECT user_id, record_date FROM power_clean
  GROUP BY user_id, record_date HAVING COUNT(*) > 1
) t;

SELECT table_name, table_collation FROM information_schema.tables
WHERE table_schema='power_mvp';
```

实测：`raw 885468`、`clean 882560`、重复 0、两表 `utf8mb4_0900_ai_ci`。

### 3.4 文件校验

导入前后 `tianchi_power.csv` MD5 均为 `AF664AA8A61EF69D53A90EC076D99DDA`。

## 4. 两份脚本阅读总结与预测设计

### 4.1 现有脚本

`P1_data_cleaning.py`

- 输入/输出：`../data/tianchi_power.csv` → `../data/clean_power.csv`（占位路径）
- 方法：解析日期排序 → 去空、`power<=0`、`power>=1e7` → 每企业前 2 个日期剔除 → 去重
- 问题：路径硬编码；冷启动阈值无材料依据；注释称“补齐缺失日期”但代码未补齐；无函数封装

`P2_feature_engineering.py`

- 输入/输出：`clean_power.csv` → `features.csv`
- 方法：日历特征 + lag 1/7/14 + rolling 7/14（shift(1)）→ `target_1..7` → 按时间切分
- 问题：`target_1..7` 是直接多步，与任务书“递归多步”不一致；依赖外部节假日表；特征前缀筛选易误纳；无种子/指标

结论【决策】：**逻辑复用、重写为模块**，不直接修改两份脚本。

### 4.2 预测模块

数据事实：`(user_id, record_date)` 无重复，当前无需聚合；未来若重复，按该键求和并记录行数。

特征（仅日期派生）：

- 年、月、日、星期、是否周末、月初/月末、季度、年内 sin/cos
- lag_1、lag_7、lag_14
- rolling 7/14 均值、标准差（均 shift(1)）
- 不使用节假日、行业、班制、生产状态

模型：

- 7 天 = 递归多步：单步模型预测 t+1，回填后重算特征，继续预测 t+2…t+7
- 主模型：LightGBM 全局模型（user_id 类别特征）
- 基线：企业历史均值、季节朴素（上周同星期）、SARIMAX（`order=(1,1,1), seasonal_order=(0,0,0,7)`）

评估协议：

- 训练 ≤2016-05-31；验证 2016-06-01~06-28；测试窗口首日 06-29 起每 7 天一个，共 9 个
- 主指标 2016-06-29~08-30（63 天）；08-31 单独 h=1 补充
- 每窗口只用首日前的数据，禁止未来数据；禁止随机切分/shuffle
- 种子：`random.seed(42)`、`numpy.random.seed(42)`、LightGBM `random_state=42`
- 指标：MAPE（%）、RMSE（kWh）、MAE（kWh）；主口径为全部预测点汇总，另出 h=1..7 分步误差
- 可复现：固定版本/切分/种子，重跑指标差异 ≤1e-6
- SARIMAX 仅在 100 家固定抽样企业（seed=42）上评估；LightGBM 与两个朴素基线覆盖全部 1,454 家；报告注明样本范围
- SHAP：TreeExplainer，单企业单日重要性/瀑布图；依赖图暂缓

计划模块：`core/data.py`、`core/features.py`、`core/forecast.py`、`core/evaluate.py`、`core/explain.py`。

## 5. 数据边界导致的降级项

| 任务书要求 | 降级结果 | 原因 |
|---|---|---|
| 企业属性档案（行业/班制/生产状态） | 仅 user_id + 别名 | CSV 无此数据，不引入外部映射 |
| 班制缺失补全 | 无法实现 | 无班制字段 |
| 节假日特征/分析 | 仅周末标记 | 不引入外部节假日表 |
| SHAP 业务归因 | 只能归因到时间/滞后/滚动 | 特征受限 |
| 错峰生产建议 | 仅峰谷时段与工作日/周末建议 | 无班制与生产状态 |
| 数据治理展示 | 仅 16 家缺 1–2 天与极端值 | 实际数据无任务书描述的缺失/口径问题 |
| Hadoop/Spark | pandas 单机 | 用户明确暂缓 |
| Streamlit | Flask | 用户明确替换，README 记录理由 |
| MySQL → SQLite | 不允许 | 用户明确要求 MySQL |

## 6. 假设与待确认

| # | 假设 | 验证方式 | 状态 |
|---|---|---|---|
| A1 | MySQL 可用 | 已建库/导入/查询 | 已关闭 |
| A2 | `power_consumption` 日用电量、kWh | 用户答复 | 已确认 |
| A3 | `user_id` 等同企业 | 用户答复 | 已确认 |
| A4 | 当前数据无需聚合 | 重复键 0 | 已确认 |
| A5 | SARIMAX 抽样 100 家可代表整体 | 编码阶段与全量 LightGBM 对比 | 待验证 |
| A6 | 9 个窗口足以评估 | 编码阶段分步误差曲线 | 待验证 |
| A7 | 脚本逻辑复用、代码重写 | 已读代码 | 已确认 |
