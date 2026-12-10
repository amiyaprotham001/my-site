"""Track in-flight media bytes against each user's storage quota."""

from alembic import op
import sqlalchemy as sa

revision = "0004_job_storage_reservations"
down_revision = "0003_shared_rate_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "storage_reserved_bytes",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("jobs", "storage_reserved_bytes")
