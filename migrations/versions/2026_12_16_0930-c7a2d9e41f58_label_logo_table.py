"""label logo table.

Revision ID: c7a2d9e41f58
Revises: b4c81e2f6a37
Create Date: 2026-12-16 09:30:00.000000
"""

import json
from datetime import datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "c7a2d9e41f58"
down_revision = "b4c81e2f6a37"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create label_logo and move any logos from the short-lived label_logos setting into it."""
    table = op.create_table(
        "label_logo",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("registered", sa.DateTime(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("data_url", sa.Text(), nullable=False, comment="The image as a data: URL (small PNG or JPEG)."),
    )
    conn = op.get_bind()
    row = conn.execute(sa.text("SELECT value FROM setting WHERE key = 'label_logos'")).fetchone()
    if row is not None:
        try:
            logos = json.loads(row[0])
        except ValueError:
            logos = []
        now = datetime.utcnow().replace(microsecond=0)
        rows = [
            {
                "id": str(logo["id"])[:64],
                "registered": now,
                "name": str(logo.get("name") or "Logo")[:128],
                "data_url": logo["dataUrl"],
            }
            for logo in logos
            if isinstance(logo, dict) and logo.get("id") and isinstance(logo.get("dataUrl"), str)
        ]
        if rows:
            op.bulk_insert(table, rows)
        conn.execute(sa.text("DELETE FROM setting WHERE key = 'label_logos'"))


def downgrade() -> None:
    """Drop the label_logo table (its logos are lost)."""
    op.drop_table("label_logo")
