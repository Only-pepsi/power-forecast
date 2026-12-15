-- 004_load_raw.sql
-- 将原始 CSV 全量导入 power_raw；不修改源文件；可重复执行（先清空目标表）
USE power_mvp;
TRUNCATE TABLE power_raw;
LOAD DATA LOCAL INFILE 'tianchi_power.csv'
INTO TABLE power_raw
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\r\n'
IGNORE 1 LINES
(@d, user_id, power_consumption)
SET record_date = STR_TO_DATE(@d, '%Y/%m/%d');
