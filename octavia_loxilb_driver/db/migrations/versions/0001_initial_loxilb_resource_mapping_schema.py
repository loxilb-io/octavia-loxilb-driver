"""initial loxilb_resource_mapping schema

Revision ID: 0001
Revises:
Create Date: 2026-05-24 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "loxilb_resource_mapping",
        sa.Column("octavia_id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("octavia_resource_type", sa.String(32), nullable=False),
        sa.Column("service_name", sa.String(255), nullable=False),
        sa.Column("vip", sa.String(45), nullable=True),
        sa.Column("port", sa.Integer, nullable=True),
        sa.Column("original_protocol", sa.String(32), nullable=True),
        sa.Column("loxilb_collapsed_protocol", sa.String(32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime,
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime,
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "service_name", "octavia_resource_type", name="uq_service_resource"
        ),
    )
    op.create_table(
        "loxilb_member_mapping",
        sa.Column("member_id", sa.String(36), primary_key=True),
        sa.Column("octavia_pool_id", sa.String(36), nullable=False),
        sa.Column("service_name", sa.String(255), nullable=False),
        sa.Column("endpoint_ip", sa.String(45), nullable=False),
        sa.Column("target_port", sa.Integer, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime,
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["octavia_pool_id"],
            ["loxilb_resource_mapping.octavia_id"],
            ondelete="CASCADE",
            name="fk_member_to_resource",
        ),
        sa.UniqueConstraint(
            "service_name", "endpoint_ip", "target_port", name="uq_member_endpoint"
        ),
    )
    op.create_index(
        "ix_member_pool_id", "loxilb_member_mapping", ["octavia_pool_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_member_pool_id", table_name="loxilb_member_mapping")
    op.drop_table("loxilb_member_mapping")
    op.drop_table("loxilb_resource_mapping")
