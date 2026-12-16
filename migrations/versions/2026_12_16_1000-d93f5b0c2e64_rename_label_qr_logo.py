"""rename label_logo to label_QR_logo (the logo table and the vendor column).

Revision ID: d93f5b0c2e64
Revises: c7a2d9e41f58
Create Date: 2026-12-16 10:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "d93f5b0c2e64"
down_revision = "c7a2d9e41f58"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Rename the logo table and the vendor column; data is kept."""
    op.rename_table("label_logo", "label_QR_logo")
    with op.batch_alter_table("vendor") as batch_op:
        batch_op.alter_column(
            "label_logo",
            new_column_name="label_QR_logo",
            existing_type=sa.String(length=64),
            existing_nullable=True,
        )


def downgrade() -> None:
    """Rename them back."""
    with op.batch_alter_table("vendor") as batch_op:
        batch_op.alter_column(
            "label_QR_logo",
            new_column_name="label_logo",
            existing_type=sa.String(length=64),
            existing_nullable=True,
        )
    op.rename_table("label_QR_logo", "label_logo")
