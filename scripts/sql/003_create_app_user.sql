-- 003_create_app_user.sql
-- 账号名固定；密码由执行方通过会话变量 @app_password 注入。
-- 本脚本不含任何明文密码，可重复执行。
SET @app_password = IFNULL(@app_password, '');
SET @create_local = CONCAT("CREATE USER IF NOT EXISTS 'power_app'@'localhost' IDENTIFIED BY '", REPLACE(@app_password, "'", "''"), "'");
PREPARE s1 FROM @create_local;
EXECUTE s1;
DEALLOCATE PREPARE s1;
SET @alter_local = CONCAT("ALTER USER 'power_app'@'localhost' IDENTIFIED BY '", REPLACE(@app_password, "'", "''"), "'");
PREPARE s2 FROM @alter_local;
EXECUTE s2;
DEALLOCATE PREPARE s2;

SET @create_ip = CONCAT("CREATE USER IF NOT EXISTS 'power_app'@'127.0.0.1' IDENTIFIED BY '", REPLACE(@app_password, "'", "''"), "'");
PREPARE s3 FROM @create_ip;
EXECUTE s3;
DEALLOCATE PREPARE s3;
SET @alter_ip = CONCAT("ALTER USER 'power_app'@'127.0.0.1' IDENTIFIED BY '", REPLACE(@app_password, "'", "''"), "'");
PREPARE s4 FROM @alter_ip;
EXECUTE s4;
DEALLOCATE PREPARE s4;

GRANT ALL PRIVILEGES ON power_mvp.* TO 'power_app'@'localhost';
GRANT ALL PRIVILEGES ON power_mvp.* TO 'power_app'@'127.0.0.1';
FLUSH PRIVILEGES;
