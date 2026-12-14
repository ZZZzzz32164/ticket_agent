-- 建库建账号（MySQL 8.0）
-- 用法：mysql -h 127.0.0.1 -P 3307 -u root -p < scripts/mysql_init.sql
CREATE DATABASE IF NOT EXISTS ticket_agent CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS ticket_agent_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'ticket'@'%' IDENTIFIED WITH mysql_native_password BY 'ticket';
GRANT ALL PRIVILEGES ON ticket_agent.* TO 'ticket'@'%';
GRANT ALL PRIVILEGES ON ticket_agent_test.* TO 'ticket'@'%';
FLUSH PRIVILEGES;
