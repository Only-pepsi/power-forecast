-- 007_app_user.sql
-- 应用账号扩展：沿用 users 表，新增企业绑定、状态与登录时间。
-- 可重复执行；不修改 005 中预置的 admin 记录。

USE power_mvp;

-- enterprise_user_id：绑定 power_clean.user_id
SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `users` ADD COLUMN `enterprise_user_id` INT NULL COMMENT ''绑定 power_clean.user_id'' AFTER `role`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'enterprise_user_id');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

-- status：active / disabled
SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `users` ADD COLUMN `status` VARCHAR(20) NOT NULL DEFAULT ''active'' COMMENT ''active/disabled'' AFTER `enterprise_user_id`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'status');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

-- display_name：页面显示名
SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `users` ADD COLUMN `display_name` VARCHAR(100) NULL AFTER `status`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'display_name');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

-- last_login_at：最近登录时间
SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `users` ADD COLUMN `last_login_at` DATETIME NULL AFTER `display_name`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'last_login_at');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

-- 一个企业只能绑定一个账号；NULL 不受唯一键限制
SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `users` ADD UNIQUE KEY `uk_users_enterprise` (`enterprise_user_id`)',
  'SELECT 1')
  FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND INDEX_NAME = 'uk_users_enterprise');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

-- 角色 / 状态查询索引
SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `users` ADD KEY `idx_users_role_status` (`role`, `status`)',
  'SELECT 1')
  FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND INDEX_NAME = 'idx_users_role_status');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;
