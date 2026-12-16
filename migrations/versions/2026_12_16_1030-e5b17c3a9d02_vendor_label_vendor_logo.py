"""vendor label_vendor_logo, and room for bigger logo images.

Revision ID: e5b17c3a9d02
Revises: d93f5b0c2e64
Create Date: 2026-12-16 10:30:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision = "e5b17c3a9d02"
down_revision = "d93f5b0c2e64"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add vendor.label_vendor_logo; let label_QR_logo.data_url hold images over 64 KB on MySQL."""
    op.add_column(
        "vendor",
        sa.Column(
            "label_vendor_logo",
            sa.String(length=64),
            nullable=True,
            comment="Logo for Logo elements on labels: 'spoolman' or the id of a logo in label_QR_logo.",
        ),
    )
    if op.get_bind().dialect.name == "mysql":
        op.alter_column("label_QR_logo", "data_url", type_=mysql.MEDIUMTEXT(), existing_nullable=False)


def downgrade() -> None:
    """Drop vendor.label_vendor_logo."""
    op.drop_column("vendor", "label_vendor_logo")
