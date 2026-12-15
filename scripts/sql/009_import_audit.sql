-- 009_import_audit.sql
-- 导入批次、暂存与变更审计；可重复执行，不修改 001–008。

USE power_mvp;

CREATE TABLE IF NOT EXISTS power_import_batch (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id INT NOT NULL,
  filename VARCHAR(255) NOT NULL,
  file_type VARCHAR(10) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'preview',
  total_rows INT NOT NULL DEFAULT 0,
  valid_rows INT NOT NULL DEFAULT 0,
  error_rows INT NOT NULL DEFAULT 0,
  created_by INT UNSIGNED NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  committed_at DATETIME NULL,
  note VARCHAR(255) NULL,
  PRIMARY KEY (id),
  KEY idx_batch_user_time (user_id, created_at),
  KEY idx_batch_status (status),
  KEY idx_batch_creator_time (created_by, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS power_import_staging (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  batch_id BIGINT UNSIGNED NOT NULL,
  row_no INT NOT NULL,
  record_date DATE NULL,
  power_kwh INT NULL,
  error_code VARCHAR(50) NULL,
  error_message VARCHAR(255) NULL,
  raw_line VARCHAR(500) NULL,
  PRIMARY KEY (id),
  KEY idx_staging_batch_row (batch_id, row_no),
  KEY idx_staging_error (batch_id, error_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS power_change_audit (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id INT NOT NULL,
  record_date DATE NOT NULL,
  action VARCHAR(10) NOT NULL,
  old_kwh INT NULL,
  new_kwh INT NULL,
  source VARCHAR(10) NOT NULL,
  batch_id BIGINT UNSIGNED NULL,
  operator_id INT UNSIGNED NULL,
  operated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  note VARCHAR(255) NULL,
  PRIMARY KEY (id),
  KEY idx_audit_user_time (user_id, operated_at),
  KEY idx_audit_batch (batch_id),
  KEY idx_audit_action_time (action, operated_at),
  KEY idx_audit_record_date (record_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
