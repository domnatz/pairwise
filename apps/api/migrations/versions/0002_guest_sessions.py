"""Track when temporary guest workspaces expire."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("guest_expires_at", sa.DateTime(timezone=True)))
    op.create_index("ix_users_guest_expires_at", "users", ["guest_expires_at"])


def downgrade():
    op.drop_index("ix_users_guest_expires_at", table_name="users")
    op.drop_column("users", "guest_expires_at")
