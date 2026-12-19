from alembic import op
import sqlalchemy as sa


revision = "4bde78f1c203"
down_revision = "2f4b7e9c1d2a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chain_reservations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("wallet_address", sa.String(42), nullable=False),
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("nonce", sa.BigInteger(), nullable=False),
        sa.Column("approval_nonce", sa.BigInteger(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("phase", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("intent", sa.JSON(), nullable=False),
        sa.Column("tx_hash", sa.String(66), nullable=True),
        sa.Column("approval_tx_hash", sa.String(66), nullable=True),
        sa.Column("hash_history", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("resolution", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("wallet_address ~ '^0x[0-9a-f]{40}$'", name="ck_chain_reservations_wallet_address"),
        sa.CheckConstraint("chain_id IN (1, 11155111)", name="ck_chain_reservations_chain_id"),
        sa.CheckConstraint("nonce >= 0 AND nonce <= 9007199254740991", name="ck_chain_reservations_nonce"),
        sa.CheckConstraint("approval_nonce IS NULL OR (approval_nonce >= 0 AND approval_nonce <= 9007199254740991)", name="ck_chain_reservations_approval_nonce"),
        sa.CheckConstraint("kind IN ('mint', 'vault')", name="ck_chain_reservations_kind"),
        sa.CheckConstraint("phase IN ('mint', 'approval', 'deployment')", name="ck_chain_reservations_phase"),
        sa.CheckConstraint("state IN ('unresolved', 'resolved')", name="ck_chain_reservations_state"),
        sa.CheckConstraint("(state = 'unresolved' AND resolution IS NULL) OR (state = 'resolved' AND resolution IS NOT NULL AND resolution IN ('confirmed', 'reverted'))", name="ck_chain_reservations_resolution"),
        sa.CheckConstraint(
            "(kind = 'mint' AND phase = 'mint') OR "
            "(kind = 'vault' AND phase IN ('approval', 'deployment'))",
            name="ck_chain_reservations_kind_phase",
        ),
        sa.CheckConstraint(
            "tx_hash IS NULL OR (tx_hash ~ '^0x[0-9a-f]{64}$' AND "
            "tx_hash <> '0x0000000000000000000000000000000000000000000000000000000000000000')",
            name="ck_chain_reservations_tx_hash",
        ),
    )
    op.create_index(
        "uq_chain_reservations_unresolved_scope",
        "chain_reservations",
        ["wallet_address", "chain_id"],
        unique=True,
        postgresql_where=sa.text("state = 'unresolved'"),
    )


def downgrade() -> None:
    if op.get_context().as_sql:
        raise RuntimeError("Reservation downgrade requires an online unresolved-state check")
    op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
    op.execute(sa.text("LOCK TABLE chain_reservations IN ACCESS EXCLUSIVE MODE"))
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM chain_reservations WHERE state = 'unresolved')")).scalar():
        raise RuntimeError("Cannot drop unresolved chain reservations")
    op.drop_index("uq_chain_reservations_unresolved_scope", table_name="chain_reservations")
    op.drop_table("chain_reservations")
