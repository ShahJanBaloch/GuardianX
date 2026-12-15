-- Reference schema for GUARDIAN-X. Prefer: alembic upgrade head.
-- Database and application-user provisioning are handled by scripts/create_mysql_app_user.py.

CREATE DATABASE IF NOT EXISTS guardian_x CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE guardian_x;

CREATE TABLE IF NOT EXISTS users (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  full_name VARCHAR(160) NOT NULL,
  username VARCHAR(80) NULL,
  employee_id VARCHAR(80) NULL,
  department VARCHAR(120) NOT NULL,
  role VARCHAR(20) NOT NULL DEFAULT 'user',
  pin_hash VARCHAR(255) NOT NULL COMMENT 'bcrypt encoded hash; never plaintext',
  fingerprint_template_id SMALLINT UNSIGNED NULL,
  fingerprint_enrolled BOOLEAN NOT NULL DEFAULT FALSE,
  fingerprint_enrolled_at TIMESTAMP(6) NULL,
  face_reference VARCHAR(1024) NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_username (username),
  UNIQUE KEY uq_users_employee_id (employee_id),
  UNIQUE KEY uq_users_fingerprint_template (fingerprint_template_id),
  KEY ix_users_status_role (status, role),
  CONSTRAINT ck_users_identity CHECK (username IS NOT NULL OR employee_id IS NOT NULL),
  CONSTRAINT ck_users_role CHECK (role IN ('admin', 'operator', 'user')),
  CONSTRAINT ck_users_status CHECK (status IN ('pending', 'active', 'disabled')),
  CONSTRAINT ck_users_fingerprint_id CHECK (fingerprint_template_id IS NULL OR fingerprint_template_id BETWEEN 1 AND 127),
  CONSTRAINT ck_users_fingerprint_state CHECK ((fingerprint_enrolled = FALSE AND fingerprint_template_id IS NULL) OR (fingerprint_enrolled = TRUE AND fingerprint_template_id IS NOT NULL))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS face_profiles (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  created_by_id BIGINT UNSIGNED NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_face_profiles_user (user_id),
  KEY ix_face_profiles_created_by (created_by_id),
  CONSTRAINT fk_face_profile_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_face_profile_creator FOREIGN KEY (created_by_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS face_photos (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  profile_id BIGINT UNSIGNED NOT NULL,
  image_path VARCHAR(1024) NOT NULL,
  original_filename VARCHAR(255) NOT NULL,
  image_sha256 VARCHAR(64) NOT NULL,
  embedding BLOB(512) NOT NULL COMMENT '128 float32 SFace values; never return through public APIs',
  width INT NOT NULL,
  height INT NOT NULL,
  face_box JSON NOT NULL,
  detection_confidence DECIMAL(6,5) NOT NULL,
  sharpness DECIMAL(12,3) NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_face_photos_image_sha256 (image_sha256),
  KEY ix_face_photos_profile_created (profile_id, created_at),
  CONSTRAINT fk_face_photo_profile FOREIGN KEY (profile_id) REFERENCES face_profiles(id) ON DELETE CASCADE,
  CONSTRAINT ck_face_photo_dimensions CHECK (width > 0 AND height > 0),
  CONSTRAINT ck_face_photo_detection CHECK (detection_confidence >= 0 AND detection_confidence <= 1),
  CONSTRAINT ck_face_photo_sharpness CHECK (sharpness >= 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS authentication_logs (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NULL,
  authentication_method VARCHAR(32) NOT NULL,
  result VARCHAR(20) NOT NULL,
  failure_reason VARCHAR(255) NULL,
  timestamp TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY ix_auth_user_timestamp (user_id, timestamp),
  KEY ix_auth_result_timestamp (result, timestamp),
  CONSTRAINT fk_auth_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT ck_auth_method CHECK (authentication_method IN ('fingerprint', 'pin', 'fingerprint+pin', 'admin')),
  CONSTRAINT ck_auth_result CHECK (result IN ('success', 'failure', 'locked_out'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS security_events (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  event_type VARCHAR(64) NOT NULL,
  severity VARCHAR(20) NOT NULL DEFAULT 'info',
  description VARCHAR(500) NOT NULL,
  user_id BIGINT UNSIGNED NULL,
  photo_path VARCHAR(1024) NULL,
  video_path VARCHAR(1024) NULL,
  timestamp TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  verification_status VARCHAR(20) NOT NULL DEFAULT 'unverified',
  detection_class VARCHAR(100) NULL,
  confidence DECIMAL(6,5) NULL,
  camera_id INT NULL,
  metadata_json JSON NULL,
  notified BOOLEAN NOT NULL DEFAULT FALSE,
  PRIMARY KEY (id),
  KEY ix_security_event_type_timestamp (event_type, timestamp),
  KEY ix_security_event_severity_timestamp (severity, timestamp),
  KEY ix_security_event_user_timestamp (user_id, timestamp),
  CONSTRAINT fk_security_event_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT ck_security_event_severity CHECK (severity IN ('info', 'warning', 'critical')),
  CONSTRAINT ck_event_verification CHECK (verification_status IN ('unverified', 'reviewed', 'confirmed', 'dismissed')),
  CONSTRAINT ck_event_confidence CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS alerts (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  event_id BIGINT UNSIGNED NOT NULL,
  alert_type VARCHAR(64) NOT NULL,
  severity VARCHAR(20) NOT NULL DEFAULT 'warning',
  message VARCHAR(500) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'open',
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY ix_alert_event (event_id),
  KEY ix_alert_status_created (status, created_at),
  KEY ix_alert_type_created (alert_type, created_at),
  CONSTRAINT fk_alert_event FOREIGN KEY (event_id) REFERENCES security_events(id) ON DELETE CASCADE,
  CONSTRAINT ck_alert_severity CHECK (severity IN ('info', 'warning', 'critical')),
  CONSTRAINT ck_alert_status CHECK (status IN ('open', 'acknowledged', 'closed'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS alert_reviews (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  event_id BIGINT UNSIGNED NOT NULL,
  reviewer_id BIGINT UNSIGNED NULL,
  previous_user_id BIGINT UNSIGNED NULL,
  associated_user_id BIGINT UNSIGNED NULL,
  previous_status VARCHAR(20) NOT NULL,
  new_status VARCHAR(20) NOT NULL,
  note VARCHAR(500) NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY ix_alert_review_event_created (event_id, created_at),
  KEY ix_alert_review_previous_user (previous_user_id),
  KEY ix_alert_review_associated_user (associated_user_id),
  CONSTRAINT fk_alert_review_event FOREIGN KEY (event_id) REFERENCES security_events(id) ON DELETE CASCADE,
  CONSTRAINT fk_alert_review_reviewer FOREIGN KEY (reviewer_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT fk_alert_review_previous_user FOREIGN KEY (previous_user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT fk_alert_review_associated_user FOREIGN KEY (associated_user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT ck_alert_review_status CHECK (new_status IN ('reviewed', 'confirmed', 'dismissed'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS access_logs (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NULL,
  access_result VARCHAR(20) NOT NULL,
  fingerprint_verified BOOLEAN NOT NULL DEFAULT FALSE,
  pin_verified BOOLEAN NOT NULL DEFAULT FALSE,
  door_status VARCHAR(20) NOT NULL DEFAULT 'unknown',
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY ix_access_user_created (user_id, created_at),
  KEY ix_access_result_created (access_result, created_at),
  CONSTRAINT fk_access_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT ck_access_result CHECK (access_result IN ('granted', 'denied', 'locked_out', 'error')),
  CONSTRAINT ck_access_door_status CHECK (door_status IN ('open', 'closed', 'unknown'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS system_logs (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  component VARCHAR(80) NOT NULL,
  message TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'info',
  timestamp TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY ix_system_component_timestamp (component, timestamp),
  KEY ix_system_status_timestamp (status, timestamp),
  CONSTRAINT ck_system_log_status CHECK (status IN ('debug', 'info', 'warning', 'error', 'critical'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS system_settings (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  setting_key VARCHAR(100) NOT NULL,
  setting_value TEXT NOT NULL,
  updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_system_settings_key (setting_key)
) ENGINE=InnoDB;
