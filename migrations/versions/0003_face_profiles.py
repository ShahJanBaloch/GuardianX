"""Add MySQL-backed administrator-managed face profiles and samples."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0003_face_profiles"
down_revision = "0002_alert_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "face_profiles",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("user_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", mysql.TIMESTAMP(fsp=6), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP(6)")),
        sa.Column(
            "updated_at",
            mysql.TIMESTAMP(fsp=6),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(6)"),
            server_onupdate=sa.text("CURRENT_TIMESTAMP(6)"),
        ),
        sa.UniqueConstraint("user_id", name="uq_face_profiles_user"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("ix_face_profiles_created_by", "face_profiles", ["created_by_id"])

    op.create_table(
        "face_photos",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("profile_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("face_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("image_path", sa.String(1024), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("image_sha256", sa.String(64), nullable=False),
        sa.Column("embedding", mysql.BLOB(512), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("face_box", sa.JSON(), nullable=False),
        sa.Column("detection_confidence", sa.Numeric(6, 5), nullable=False),
        sa.Column("sharpness", sa.Numeric(12, 3), nullable=False),
        sa.Column("created_at", mysql.TIMESTAMP(fsp=6), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP(6)")),
        sa.UniqueConstraint("image_sha256", name="uq_face_photos_image_sha256"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("ix_face_photos_profile_created", "face_photos", ["profile_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_face_photos_profile_created", table_name="face_photos")
    op.drop_table("face_photos")
    op.drop_index("ix_face_profiles_created_by", table_name="face_profiles")
    op.drop_table("face_profiles")
