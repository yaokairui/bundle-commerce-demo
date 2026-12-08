"""Add offline QR payments and payment settings."""

from alembic import op
import sqlalchemy as sa

revision = "0003_qrcode_payments"
down_revision = "0002_double12_buy_gift"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("pay_mode", sa.String(16), nullable=True))
        batch_op.add_column(sa.Column("pay_proof_url", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("pay_proof_count", sa.Integer(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("pay_claimed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("pay_review_note", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("pay_channel", sa.String(16), nullable=True))
        batch_op.add_column(sa.Column("pay_review_reminded", sa.Boolean(), server_default=sa.false(), nullable=False))

    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("pay_review_reminded")
        batch_op.drop_column("pay_channel")
        batch_op.drop_column("pay_review_note")
        batch_op.drop_column("pay_claimed_at")
        batch_op.drop_column("pay_proof_count")
        batch_op.drop_column("pay_proof_url")
        batch_op.drop_column("pay_mode")
