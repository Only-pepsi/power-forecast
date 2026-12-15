CREATE TABLE IF NOT EXISTS users (
  id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  username VARCHAR(50) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  role VARCHAR(20) NOT NULL DEFAULT 'user',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT IGNORE INTO users (id, username, password_hash, role)
VALUES (
  1,
  'admin',
  'scrypt:32768:8:1$0dnDQBzbqfF2zVON$47b65ffbe7bba60417ffc6112f6704c553501f69a76795e33cda079fb2e3c059cb0bdd3c9533cba47cea37c05d2ee22e76927f2473bd372153ae3506d45827c8',
  'admin'
);
