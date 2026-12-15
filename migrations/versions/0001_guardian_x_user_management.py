"""Create the GUARDIAN-X user and audit schema."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0001_guardian_x_user_management"
down_revision = None
branch_labels = None
depends_on = None


def _timestamp():
    return mysql.TIMESTAMP(fsp=6)


def upgrade() -> None:
    ts = _timestamp()
    default_ts = {"server_default": sa.text("CURRENT_TIMESTAMP(6)")}
    op.create_table(
        "users",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("username", sa.String(80), nullable=True),
        sa.Column("employee_id", sa.String(80), nullable=True),
        sa.Column("department", sa.String(120), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default=sa.text("'user'")),
        sa.Column("pin_hash", sa.String(255), nullable=False),
        sa.Column("fingerprint_template_id", mysql.SMALLINT(unsigned=True), nullable=True),
        sa.Column("fingerprint_enrolled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("fingerprint_enrolled_at", ts, nullable=True),
        sa.Column("face_reference", sa.String(1024), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("created_at", ts, nullable=False, **default_ts),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.UniqueConstraint("employee_id", name="uq_users_employee_id"),
        sa.UniqueConstraint("fingerprint_template_id", name="uq_users_fingerprint_template"),
        sa.CheckConstraint("username IS NOT NULL OR employee_id IS NOT NULL", name="ck_users_identity"),
        sa.CheckConstraint("role IN ('admin', 'operator', 'user')", name="ck_users_role"),
        sa.CheckConstraint("status IN ('pending', 'active', 'disabled')", name="ck_users_status"),
        sa.CheckConstraint("fingerprint_template_id IS NULL OR fingerprint_template_id BETWEEN 1 AND 127", name="ck_users_fingerprint_id"),
        sa.CheckConstraint("(fingerprint_enrolled = 0 AND fingerprint_template_id IS NULL) OR (fingerprint_enrolled = 1 AND fingerprint_template_id IS NOT NULL)", name="ck_users_fingerprint_state"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index("ix_users_status_role", "users", ["status", "role"])

    op.create_table(
        "authentication_logs",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("user_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("authentication_method", sa.String(32), nullable=False),
        sa.Column("result", sa.String(20), nullable=False),
        sa.Column("failure_reason", sa.String(255), nullable=True),
        sa.Column("timestamp", ts, nullable=False, **default_ts),
        sa.CheckConstraint("authentication_method IN ('fingerprint', 'pin', 'fingerprint+pin', 'admin')", name="ck_auth_method"),
        sa.CheckConstraint("result IN ('success', 'failure', 'locked_out')", name="ck_auth_result"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index("ix_auth_user_timestamp", "authentication_logs", ["user_id", "timestamp"])
    op.create_index("ix_auth_result_timestamp", "authentication_logs", ["result", "timestamp"])

    op.create_table(
        "security_events",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, server_default=sa.text("'info'")),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("user_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("photo_path", sa.String(1024), nullable=True),
        sa.Column("video_path", sa.String(1024), nullable=True),
        sa.Column("timestamp", ts, nullable=False, **default_ts),
        sa.Column("verification_status", sa.String(20), nullable=False, server_default=sa.text("'unverified'")),
        sa.Column("detection_class", sa.String(100), nullable=True),
        sa.Column("confidence", sa.Numeric(6, 5), nullable=True),
        sa.Column("camera_id", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("notified", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.CheckConstraint("severity IN ('info', 'warning', 'critical')", name="ck_security_event_severity"),
        sa.CheckConstraint("verification_status IN ('unverified', 'reviewed', 'confirmed', 'dismissed')", name="ck_event_verification"),
        sa.CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_event_confidence"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index("ix_security_event_type_timestamp", "security_events", ["event_type", "timestamp"])
    op.create_index("ix_security_event_severity_timestamp", "security_events", ["severity", "timestamp"])
    op.create_index("ix_security_event_user_timestamp", "security_events", ["user_id", "timestamp"])

    op.create_table(
        "alerts",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("event_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("security_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alert_type", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, server_default=sa.text("'warning'")),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'open'")),
        sa.Column("created_at", ts, nullable=False, **default_ts),
        sa.CheckConstraint("severity IN ('info', 'warning', 'critical')", name="ck_alert_severity"),
        sa.CheckConstraint("status IN ('open', 'acknowledged', 'closed')", name="ck_alert_status"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index("ix_alert_event", "alerts", ["event_id"])
    op.create_index("ix_alert_status_created", "alerts", ["status", "created_at"])
    op.create_index("ix_alert_type_created", "alerts", ["alert_type", "created_at"])

    op.create_table(
        "access_logs",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("user_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("access_result", sa.String(20), nullable=False),
        sa.Column("fingerprint_verified", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("pin_verified", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("door_status", sa.String(20), nullable=False, server_default=sa.text("'unknown'")),
        sa.Column("created_at", ts, nullable=False, **default_ts),
        sa.CheckConstraint("access_result IN ('granted', 'denied', 'locked_out', 'error')", name="ck_access_result"),
        sa.CheckConstraint("door_status IN ('open', 'closed', 'unknown')", name="ck_access_door_status"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index("ix_access_user_created", "access_logs", ["user_id", "created_at"])
    op.create_index("ix_access_result_created", "access_logs", ["access_result", "created_at"])

    op.create_table(
        "system_logs",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("component", sa.String(80), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'info'")),
        sa.Column("timestamp", ts, nullable=False, **default_ts),
        sa.CheckConstraint("status IN ('debug', 'info', 'warning', 'error', 'critical')", name="ck_system_log_status"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index("ix_system_component_timestamp", "system_logs", ["component", "timestamp"])
    op.create_index("ix_system_status_timestamp", "system_logs", ["status", "timestamp"])

    op.create_table(
        "system_settings",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("setting_key", sa.String(100), nullable=False),
        sa.Column("setting_value", sa.Text(), nullable=False),
        sa.Column("updated_at", ts, nullable=False, server_default=sa.text("CURRENT_TIMESTAMP(6)"), server_onupdate=sa.text("CURRENT_TIMESTAMP(6)")),
        sa.UniqueConstraint("setting_key", name="uq_system_settings_key"),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )


def downgrade() -> None:
    op.drop_table("system_settings")
    op.drop_index("ix_system_status_timestamp", table_name="system_logs")
    op.drop_index("ix_system_component_timestamp", table_name="system_logs")
    op.drop_table("system_logs")
    op.drop_index("ix_access_result_created", table_name="access_logs")
    op.drop_index("ix_access_user_created", table_name="access_logs")
    op.drop_table("access_logs")
    op.drop_index("ix_alert_type_created", table_name="alerts")
    op.drop_index("ix_alert_status_created", table_name="alerts")
    op.drop_index("ix_alert_event", table_name="alerts")
    op.drop_table("alerts")
    op.drop_index("ix_security_event_user_timestamp", table_name="security_events")
    op.drop_index("ix_security_event_severity_timestamp", table_name="security_events")
    op.drop_index("ix_security_event_type_timestamp", table_name="security_events")
    op.drop_table("security_events")
    op.drop_index("ix_auth_result_timestamp", table_name="authentication_logs")
    op.drop_index("ix_auth_user_timestamp", table_name="authentication_logs")
    op.drop_table("authentication_logs")
    op.drop_index("ix_users_status_role", table_name="users")
    op.drop_table("users")
