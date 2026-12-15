-- 008_enterprise_profile_extend.sql
-- 扩展企业用能档案；可重复执行，不覆盖既有 alias/remark。

USE power_mvp;

SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD COLUMN `enterprise_name` VARCHAR(100) NULL AFTER `user_id`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND COLUMN_NAME = 'enterprise_name');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD COLUMN `credit_code` VARCHAR(32) NULL AFTER `enterprise_name`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND COLUMN_NAME = 'credit_code');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD COLUMN `contact_name` VARCHAR(50) NULL AFTER `credit_code`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND COLUMN_NAME = 'contact_name');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD COLUMN `contact_phone` VARCHAR(20) NULL AFTER `contact_name`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND COLUMN_NAME = 'contact_phone');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD COLUMN `industry` VARCHAR(50) NULL AFTER `contact_phone`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND COLUMN_NAME = 'industry');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD COLUMN `shift_system` VARCHAR(20) NULL AFTER `industry`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND COLUMN_NAME = 'shift_system');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD COLUMN `production_status` VARCHAR(20) NULL AFTER `shift_system`',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND COLUMN_NAME = 'production_status');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;

-- 统一社会信用代码唯一；NULL 不受唯一键限制
SET @s = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `enterprise_profile` ADD UNIQUE KEY `uk_profile_credit_code` (`credit_code`)',
  'SELECT 1')
  FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enterprise_profile' AND INDEX_NAME = 'uk_profile_credit_code');
PREPARE st FROM @s;
EXECUTE st;
DEALLOCATE PREPARE st;
