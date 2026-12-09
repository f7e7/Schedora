"""Support validity deadlines on role grants and proposed grants."""

import sqlalchemy as sa
from alembic import op

revision = "20261209_20"
down_revision = "20261209_19"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("identity_grants", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.add_column("identity_invitations", sa.Column("grant_expires_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM identity_grants WHERE expires_at IS NOT NULL)
            OR EXISTS (SELECT 1 FROM identity_invitations WHERE grant_expires_at IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot remove configured grant expiry';
            END IF;
        END $$;
    """)
    op.drop_column("identity_invitations", "grant_expires_at")
    op.drop_column("identity_grants", "expires_at")
