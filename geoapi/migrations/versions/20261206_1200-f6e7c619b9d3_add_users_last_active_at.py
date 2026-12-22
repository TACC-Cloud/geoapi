"""add users.last_active_at

Revision ID: f6e7c619b9d3
Revises: 9ff599c0a0b4
Create Date: 2026-12-06 12:00:00.000000

"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "f6e7c619b9d3"
down_revision = "9ff599c0a0b4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        op.f("ix_users_last_active_at"), "users", ["last_active_at"], unique=False
    )

    # Users holding tokens start their idle period at deploy time; otherwise the
    # first cleanup would treat them as idle and clear everyone's tokens
    op.execute("""
        UPDATE users
        SET last_active_at = now()
        WHERE id IN (
            SELECT user_id FROM auth
            WHERE access_token IS NOT NULL OR refresh_token IS NOT NULL
        )
        """)


def downgrade():
    op.drop_index(op.f("ix_users_last_active_at"), table_name="users")
    op.drop_column("users", "last_active_at")
