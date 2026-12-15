"""Record administrator associations for unknown-person events."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0004_event_associations"
down_revision = "0003_face_profiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "alert_reviews",
        sa.Column("previous_user_id", mysql.BIGINT(unsigned=True), nullable=True),
    )
    op.add_column(
        "alert_reviews",
        sa.Column("associated_user_id", mysql.BIGINT(unsigned=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_alert_review_previous_user",
        "alert_reviews",
        "users",
        ["previous_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_alert_review_associated_user",
        "alert_reviews",
        "users",
        ["associated_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_alert_review_previous_user", "alert_reviews", ["previous_user_id"])
    op.create_index("ix_alert_review_associated_user", "alert_reviews", ["associated_user_id"])


def downgrade() -> None:
    op.drop_index("ix_alert_review_associated_user", table_name="alert_reviews")
    op.drop_index("ix_alert_review_previous_user", table_name="alert_reviews")
    op.drop_constraint("fk_alert_review_associated_user", "alert_reviews", type_="foreignkey")
    op.drop_constraint("fk_alert_review_previous_user", "alert_reviews", type_="foreignkey")
    op.drop_column("alert_reviews", "associated_user_id")
    op.drop_column("alert_reviews", "previous_user_id")
