-- 002_create_tables.sql
-- 可重复执行；原始表保留 CSV 全量，清洗表按 P1 规则生成
USE power_mvp;

CREATE TABLE IF NOT EXISTS power_raw (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  record_date DATE NOT NULL,
  user_id INT NOT NULL,
  power_consumption INT NOT NULL,
  PRIMARY KEY (id),
  KEY idx_raw_user_date (user_id, record_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS power_clean (
  user_id INT NOT NULL,
  record_date DATE NOT NULL,
  power_kwh INT NOT NULL,
  PRIMARY KEY (user_id, record_date),
  KEY idx_clean_date (record_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
