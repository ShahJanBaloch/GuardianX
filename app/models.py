"""SQLAlchemy models for the GUARDIAN-X MySQL database."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    JSON,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.mysql import BIGINT, SMALLINT as MYSQL_SMALLINT, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship, synonym

from app.database import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("username IS NOT NULL OR employee_id IS NOT NULL", name="ck_users_identity"),
        CheckConstraint("role IN ('admin', 'operator', 'user')", name="ck_users_role"),
        CheckConstraint("status IN ('pending', 'active', 'disabled')", name="ck_users_status"),
        CheckConstraint(
            "fingerprint_template_id IS NULL OR fingerprint_template_id BETWEEN 1 AND 127",
            name="ck_users_fingerprint_id",
        ),
        CheckConstraint(
            "(fingerprint_enrolled = 0 AND fingerprint_template_id IS NULL) OR "
            "(fingerprint_enrolled = 1 AND fingerprint_template_id IS NOT NULL)",
            name="ck_users_fingerprint_state",
        ),
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("employee_id", name="uq_users_employee_id"),
        UniqueConstraint("fingerprint_template_id", name="uq_users_fingerprint_template"),
        Index("ix_users_status_role", "status", "role"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    employee_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    department: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'user'"))
    pin_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    fingerprint_template_id: Mapped[int | None] = mapped_column(MYSQL_SMALLINT(unsigned=True), nullable=True)
    fingerprint_enrolled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    fingerprint_enrolled_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(fsp=6), nullable=True)
    face_reference: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"))
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )

    authentication_logs: Mapped[list["AuthenticationLog"]] = relationship(back_populates="user")
    security_events: Mapped[list["SecurityEvent"]] = relationship(back_populates="user")
    access_logs: Mapped[list["AccessLog"]] = relationship(back_populates="user")
    face_profile: Mapped["FaceProfile | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan",
        foreign_keys="[FaceProfile.user_id]",
    )

    # Compatibility names used by the existing login and serial modules.
    hashed_pin = synonym("pin_hash")

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    @is_active.setter
    def is_active(self, value: bool) -> None:
        self.status = "active" if value else "disabled"


class FaceProfile(Base):
    __tablename__ = "face_profiles"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_face_profiles_user"),
        Index("ix_face_profiles_created_by", "created_by_id"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6),
        nullable=False,
        server_default=func.current_timestamp(6),
        onupdate=func.current_timestamp(6),
    )

    user: Mapped[User] = relationship(back_populates="face_profile", foreign_keys="[FaceProfile.user_id]")
    photos: Mapped[list["FacePhoto"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )


class FacePhoto(Base):
    __tablename__ = "face_photos"
    __table_args__ = (
        UniqueConstraint("image_sha256", name="uq_face_photos_image_sha256"),
        Index("ix_face_photos_profile_created", "profile_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    profile_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("face_profiles.id", ondelete="CASCADE"), nullable=False
    )
    image_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    image_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[bytes] = mapped_column(LargeBinary(512), nullable=False)
    width: Mapped[int] = mapped_column(nullable=False)
    height: Mapped[int] = mapped_column(nullable=False)
    face_box: Mapped[list[int]] = mapped_column(JSON, nullable=False)
    detection_confidence: Mapped[float] = mapped_column(Numeric(6, 5), nullable=False)
    sharpness: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )

    profile: Mapped[FaceProfile] = relationship(back_populates="photos")


class AuthenticationLog(Base):
    __tablename__ = "authentication_logs"
    __table_args__ = (
        CheckConstraint(
            "authentication_method IN ('fingerprint', 'pin', 'fingerprint+pin', 'admin')",
            name="ck_auth_method",
        ),
        CheckConstraint("result IN ('success', 'failure', 'locked_out')", name="ck_auth_result"),
        Index("ix_auth_user_timestamp", "user_id", "timestamp"),
        Index("ix_auth_result_timestamp", "result", "timestamp"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    authentication_method: Mapped[str] = mapped_column(String(32), nullable=False)
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )

    user: Mapped[User | None] = relationship(back_populates="authentication_logs")
    attempted_at = synonym("timestamp")


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        CheckConstraint("severity IN ('info', 'warning', 'critical')", name="ck_security_event_severity"),
        CheckConstraint("verification_status IN ('unverified', 'reviewed', 'confirmed', 'dismissed')", name="ck_event_verification"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_event_confidence"),
        Index("ix_security_event_type_timestamp", "event_type", "timestamp"),
        Index("ix_security_event_severity_timestamp", "severity", "timestamp"),
        Index("ix_security_event_user_timestamp", "user_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'info'"))
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    photo_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    video_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )
    verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unverified'")
    )
    detection_class: Mapped[str | None] = mapped_column(String(100), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(6, 5), nullable=True)
    camera_id: Mapped[int | None] = mapped_column(nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))

    user: Mapped[User | None] = relationship(back_populates="security_events")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="event", passive_deletes=True)
    created_at = synonym("timestamp")
    image_path = synonym("photo_path")
    camera_index = synonym("camera_id")


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("severity IN ('info', 'warning', 'critical')", name="ck_alert_severity"),
        CheckConstraint("status IN ('open', 'acknowledged', 'closed')", name="ck_alert_status"),
        Index("ix_alert_event", "event_id"),
        Index("ix_alert_status_created", "status", "created_at"),
        Index("ix_alert_type_created", "alert_type", "created_at"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("security_events.id", ondelete="CASCADE"), nullable=False
    )
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'warning'"))
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'open'"))
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )

    event: Mapped[SecurityEvent] = relationship(back_populates="alerts")

    @property
    def acknowledged(self) -> bool:
        return self.status != "open"


class AlertReview(Base):
    __tablename__ = "alert_reviews"
    __table_args__ = (
        CheckConstraint("new_status IN ('reviewed', 'confirmed', 'dismissed')", name="ck_alert_review_status"),
        Index("ix_alert_review_event_created", "event_id", "created_at"),
        Index("ix_alert_review_previous_user", "previous_user_id"),
        Index("ix_alert_review_associated_user", "associated_user_id"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("security_events.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    previous_user_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    associated_user_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    previous_status: Mapped[str] = mapped_column(String(20), nullable=False)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )

    event: Mapped[SecurityEvent] = relationship(passive_deletes=True)
    reviewer: Mapped[User | None] = relationship(foreign_keys="[AlertReview.reviewer_id]")
    previous_user: Mapped[User | None] = relationship(foreign_keys="[AlertReview.previous_user_id]")
    associated_user: Mapped[User | None] = relationship(foreign_keys="[AlertReview.associated_user_id]")


class AccessLog(Base):
    """Compatibility table retained for the existing door-control worker."""

    __tablename__ = "access_logs"
    __table_args__ = (
        CheckConstraint("access_result IN ('granted', 'denied', 'locked_out', 'error')", name="ck_access_result"),
        CheckConstraint("door_status IN ('open', 'closed', 'unknown')", name="ck_access_door_status"),
        Index("ix_access_user_created", "user_id", "created_at"),
        Index("ix_access_result_created", "access_result", "created_at"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    access_result: Mapped[str] = mapped_column(String(20), nullable=False)
    fingerprint_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    pin_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    door_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'unknown'"))
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )

    user: Mapped[User | None] = relationship(back_populates="access_logs")


class SystemLog(Base):
    __tablename__ = "system_logs"
    __table_args__ = (
        CheckConstraint("status IN ('debug', 'info', 'warning', 'error', 'critical')", name="ck_system_log_status"),
        Index("ix_system_component_timestamp", "component", "timestamp"),
        Index("ix_system_status_timestamp", "status", "timestamp"),
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    component: Mapped[str] = mapped_column(String(80), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'info'"))
    timestamp: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6)
    )

    log_level = synonym("status")
    created_at = synonym("timestamp")


class SystemSetting(Base):
    __tablename__ = "system_settings"
    __table_args__ = (UniqueConstraint("setting_key", name="uq_system_settings_key"),)

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    setting_key: Mapped[str] = mapped_column(String(100), nullable=False)
    setting_value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(fsp=6), nullable=False, server_default=func.current_timestamp(6), onupdate=func.current_timestamp(6)
    )


# Compatibility aliases for the pre-existing camera and login modules.
Event = SecurityEvent
AdminUser = User
SecurityAlert = Alert
