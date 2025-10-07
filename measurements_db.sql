-- measurements_db.sql
CREATE DATABASE IF NOT EXISTS measurements_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE measurements_db;

CREATE TABLE IF NOT EXISTS measurements (
    id INT AUTO_INCREMENT PRIMARY KEY,
    value FLOAT NOT NULL,
    timestamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    path VARCHAR(255) NOT NULL,
    device_name VARCHAR(255) NOT NULL,
    port VARCHAR(255) NOT NULL
) ENGINE=InnoDB;