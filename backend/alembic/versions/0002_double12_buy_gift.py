"""double12 buy-and-gift scenes, gifts, seat limits, bonus gifts

Revision ID: 0002_double12_buy_gift
Revises: 0001_initial
Create Date: 2026-12-07 15:00:00

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_double12_buy_gift"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("packages") as batch_op:
        batch_op.add_column(sa.Column("gift_value", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(
            sa.Column("scene", sa.String(length=32), nullable=False, server_default="PRIVATE_FAMILY")
        )
        batch_op.add_column(sa.Column("max_sales_limit", sa.Integer(), nullable=True))
        batch_op.create_index("ix_packages_scene", ["scene"])

    with op.batch_alter_table("package_items") as batch_op:
        batch_op.drop_constraint("uq_package_product", type_="unique")
        batch_op.add_column(sa.Column("is_gift", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("gift_note", sa.String(length=128), nullable=True))
        batch_op.create_unique_constraint(
            "uq_package_product_gift", ["package_id", "product_id", "is_gift"]
        )

    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("scene", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("bonus_gift_note", sa.String(length=255), nullable=True))
        batch_op.create_index("ix_orders_scene", ["scene"])

    with op.batch_alter_table("order_items") as batch_op:
        batch_op.add_column(sa.Column("is_gift", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("gift_note", sa.String(length=128), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("order_items") as batch_op:
        batch_op.drop_column("gift_note")
        batch_op.drop_column("is_gift")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_index("ix_orders_scene")
        batch_op.drop_column("bonus_gift_note")
        batch_op.drop_column("scene")

    with op.batch_alter_table("package_items") as batch_op:
        batch_op.drop_constraint("uq_package_product_gift", type_="unique")
        batch_op.drop_column("gift_note")
        batch_op.drop_column("is_gift")
        batch_op.create_unique_constraint("uq_package_product", ["package_id", "product_id"])

    with op.batch_alter_table("packages") as batch_op:
        batch_op.drop_index("ix_packages_scene")
        batch_op.drop_column("max_sales_limit")
        batch_op.drop_column("scene")
        batch_op.drop_column("gift_value")
