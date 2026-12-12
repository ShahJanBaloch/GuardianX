-- GUARDIAN-X schema/data backup before face-profile migration

SET FOREIGN_KEY_CHECKS=0;

CREATE TABLE `access_logs` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned DEFAULT NULL,
  `access_result` enum('granted','denied','locked_out','error') COLLATE utf8mb4_unicode_ci NOT NULL,
  `fingerprint_verified` tinyint(1) NOT NULL DEFAULT '0',
  `pin_verified` tinyint(1) NOT NULL DEFAULT '0',
  `door_status` enum('open','closed','unknown') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'unknown',
  `created_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `ix_access_user_created` (`user_id`,`created_at`),
  KEY `ix_access_result_created` (`access_result`,`created_at`),
  CONSTRAINT `fk_access_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `authentication_logs` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned DEFAULT NULL,
  `authentication_method` enum('fingerprint','pin','fingerprint+pin','admin') COLLATE utf8mb4_unicode_ci NOT NULL,
  `result` enum('success','failure','locked_out') COLLATE utf8mb4_unicode_ci NOT NULL,
  `failure_reason` varchar(255) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `attempted_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `ix_auth_user_attempted` (`user_id`,`attempted_at`),
  KEY `ix_auth_result_attempted` (`result`,`attempted_at`),
  CONSTRAINT `fk_auth_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `security_alerts` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `alert_type` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `severity` enum('info','warning','critical') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'warning',
  `description` varchar(500) COLLATE utf8mb4_unicode_ci NOT NULL,
  `image_path` varchar(1024) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `video_path` varchar(1024) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `acknowledged` tinyint(1) NOT NULL DEFAULT '0',
  `created_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `ix_alert_type_created` (`alert_type`,`created_at`),
  KEY `ix_alert_ack_created` (`acknowledged`,`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `surveillance_events` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `event_type` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `detection_class` varchar(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `confidence` decimal(6,5) DEFAULT NULL,
  `image_path` varchar(1024) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `video_path` varchar(1024) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `camera_id` int DEFAULT NULL,
  `created_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `severity` enum('info','warning','critical') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'info',
  `description` varchar(500) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT '',
  `metadata_json` json DEFAULT NULL,
  `notified` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `ix_surveillance_type_created` (`event_type`,`created_at`),
  KEY `ix_surveillance_camera_created` (`camera_id`,`created_at`),
  CONSTRAINT `ck_event_confidence` CHECK (((`confidence` is null) or ((`confidence` >= 0) and (`confidence` <= 1))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `system_logs` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `component` varchar(80) COLLATE utf8mb4_unicode_ci NOT NULL,
  `log_level` enum('debug','info','warning','error','critical') COLLATE utf8mb4_unicode_ci NOT NULL,
  `message` text COLLATE utf8mb4_unicode_ci NOT NULL,
  `created_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `ix_system_component_created` (`component`,`created_at`),
  KEY `ix_system_level_created` (`log_level`,`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `system_settings` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `setting_key` varchar(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  `setting_value` text COLLATE utf8mb4_unicode_ci NOT NULL,
  `updated_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_system_settings_key` (`setting_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `users` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `full_name` varchar(160) COLLATE utf8mb4_unicode_ci NOT NULL,
  `username` varchar(80) COLLATE utf8mb4_unicode_ci NOT NULL,
  `hashed_pin` varchar(255) COLLATE utf8mb4_unicode_ci NOT NULL COMMENT 'bcrypt_or_Argon2id_hash_never_plaintext',
  `role` enum('admin','operator','user') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'user',
  `fingerprint_template_id` smallint unsigned DEFAULT NULL,
  `fingerprint_enrolled` tinyint(1) NOT NULL DEFAULT '0',
  `fingerprint_enrolled_at` timestamp(6) NULL DEFAULT NULL,
  `status` enum('active','disabled','pending') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'pending',
  `created_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_users_username` (`username`),
  UNIQUE KEY `uq_users_fingerprint_template` (`fingerprint_template_id`),
  KEY `ix_users_status_role` (`status`,`role`),
  CONSTRAINT `ck_users_fingerprint_id` CHECK (((`fingerprint_template_id` is null) or (`fingerprint_template_id` between 1 and 127))),
  CONSTRAINT `ck_users_fingerprint_state` CHECK ((((`fingerprint_enrolled` = false) and (`fingerprint_template_id` is null)) or ((`fingerprint_enrolled` = true) and (`fingerprint_template_id` is not null))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET FOREIGN_KEY_CHECKS=1;
