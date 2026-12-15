"""Add administrator review audit records for AI alerts."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0002_alert_reviews"
down_revision = "0001_guardian_x_user_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alert_reviews",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("event_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("security_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("previous_status", sa.String(20), nullable=False),
        sa.Column("new_status", sa.String(20), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("created_at", mysql.TIMESTAMP(fsp=6), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP(6)")),
        sa.CheckConstraint("new_status IN ('reviewed', 'confirmed', 'dismissed')", name="ck_alert_review_status"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("ix_alert_review_event_created", "alert_reviews", ["event_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_alert_review_event_created", table_name="alert_reviews")
    op.drop_table("alert_reviews")
