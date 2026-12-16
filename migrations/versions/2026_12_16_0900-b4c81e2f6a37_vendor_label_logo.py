"""vendor label logo.

Revision ID: b4c81e2f6a37
Revises: 7d3e2a91c4b5
Create Date: 2026-12-16 09:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "b4c81e2f6a37"
down_revision = "7d3e2a91c4b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add the nullable vendor.label_logo column; existing vendors have no logo."""
    op.add_column(
        "vendor",
        sa.Column(
            "label_logo",
            sa.String(length=64),
            nullable=True,
            comment="Logo for label QR codes: 'spoolman' or the id of an uploaded logo (label_logos setting).",
        ),
    )


def downgrade() -> None:
    """Drop the vendor.label_logo column."""
    op.drop_column("vendor", "label_logo")
