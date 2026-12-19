from alembic import op
import sqlalchemy as sa


revision = "6c2e91a47b80"
down_revision = "4bde78f1c203"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "offering_drafts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("creator_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_reference", sa.String(2048), nullable=True),
        sa.Column("revenue_share_bps", sa.Integer(), nullable=True),
        sa.Column("duration_months", sa.Integer(), nullable=True),
        sa.Column("funding_target", sa.Numeric(36, 18), nullable=True),
        sa.Column("funding_maximum", sa.Numeric(36, 18), nullable=True),
        sa.Column("proposed_payment_asset", sa.String(32), nullable=True),
        sa.Column("funding_deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expense_policy", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status = 'draft'", name="ck_offering_drafts_status"),
        sa.CheckConstraint("version >= 1", name="ck_offering_drafts_version"),
        sa.CheckConstraint("length(trim(title)) > 0", name="ck_offering_drafts_title"),
        sa.CheckConstraint("revenue_share_bps IS NULL OR revenue_share_bps BETWEEN 1 AND 10000", name="ck_offering_drafts_share"),
        sa.CheckConstraint("duration_months IS NULL OR duration_months > 0", name="ck_offering_drafts_duration"),
        sa.CheckConstraint("funding_target IS NULL OR funding_target > 0", name="ck_offering_drafts_target"),
        sa.CheckConstraint("funding_maximum IS NULL OR funding_maximum > 0", name="ck_offering_drafts_maximum"),
        sa.CheckConstraint("funding_target IS NULL OR funding_maximum IS NULL OR funding_target <= funding_maximum", name="ck_offering_drafts_target_maximum"),
    )
    op.create_index("ix_offering_drafts_creator_created", "offering_drafts", ["creator_id", "created_at", "id"])


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE offering_drafts IN ACCESS EXCLUSIVE MODE"))
    if connection.execute(sa.text("SELECT EXISTS (SELECT 1 FROM offering_drafts)")).scalar_one():
        raise RuntimeError("Cannot downgrade while offering drafts exist")
    op.drop_index("ix_offering_drafts_creator_created", table_name="offering_drafts")
    op.drop_table("offering_drafts")
