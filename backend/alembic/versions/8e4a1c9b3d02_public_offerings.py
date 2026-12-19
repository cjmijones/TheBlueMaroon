from alembic import op
import sqlalchemy as sa


revision = "8e4a1c9b3d02"
down_revision = "7d3f0b8a2c91"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_offering_drafts_status", "offering_drafts", type_="check")
    op.create_check_constraint("ck_offering_drafts_status", "offering_drafts", "status IN ('draft', 'published')")
    op.create_table(
        "offering_policies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("version", sa.String(80), nullable=False, unique=True),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "offering_policy_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("active_policy_id", sa.String(36), sa.ForeignKey("offering_policies.id", ondelete="RESTRICT"), nullable=True),
        sa.CheckConstraint("id = 1", name="ck_offering_policy_state_singleton"),
    )
    op.execute(sa.text("INSERT INTO offering_policy_state (id, active_policy_id) VALUES (1, NULL)"))
    op.create_table(
        "offering_publications",
        sa.Column("id", sa.String(36), sa.ForeignKey("offering_drafts.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("creator_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("application_id", sa.String(36), sa.ForeignKey("creator_applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approved_application_version", sa.Integer(), nullable=False),
        sa.Column("wallet_address", sa.String(42), nullable=False),
        sa.Column("policy_id", sa.String(36), sa.ForeignKey("offering_policies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("creator_type", sa.String(16), nullable=False),
        sa.Column("rules_snapshot", sa.JSON(), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("terms_hash", sa.String(66), nullable=False),
        sa.Column("publication_status", sa.String(16), nullable=False, server_default="published"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("publication_status = 'published'", name="ck_offering_publications_status"),
        sa.CheckConstraint("creator_type IN ('individual', 'business')", name="ck_offering_publications_creator_type"),
    )
    op.create_index("ix_offering_publications_published", "offering_publications", ["publication_status", "published_at", "id"])


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text(
        "LOCK TABLE offering_drafts, offering_policies, offering_policy_state, offering_publications IN ACCESS EXCLUSIVE MODE"
    ))
    if connection.execute(sa.text("SELECT EXISTS (SELECT 1 FROM offering_publications) OR EXISTS (SELECT 1 FROM offering_policies) OR EXISTS (SELECT 1 FROM offering_drafts WHERE status = 'published')")).scalar_one():
        raise RuntimeError("Cannot downgrade while offering publications or policy records exist")
    op.drop_index("ix_offering_publications_published", table_name="offering_publications")
    op.drop_table("offering_publications")
    op.drop_table("offering_policy_state")
    op.drop_table("offering_policies")
    op.drop_constraint("ck_offering_drafts_status", "offering_drafts", type_="check")
    op.create_check_constraint("ck_offering_drafts_status", "offering_drafts", "status = 'draft'")
