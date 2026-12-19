from alembic import op
import sqlalchemy as sa


revision = "7d3f0b8a2c91"
down_revision = "6c2e91a47b80"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "creator_applications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("applicant_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("applicant_type", sa.String(16), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("business_name", sa.String(200), nullable=True),
        sa.Column("representative_role", sa.String(200), nullable=True),
        sa.Column("creator_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("audience_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("sample_content_title", sa.String(200), nullable=False, server_default=""),
        sa.Column("sample_content_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("rights_statement", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_reference", sa.String(2048), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewer_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("business_identity_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("representative_authority_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_rights_checked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("business_identity_checked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("representative_authority_checked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("applicant_id", name="uq_creator_applications_applicant"),
        sa.CheckConstraint("applicant_type IN ('individual', 'business')", name="ck_creator_applications_type"),
        sa.CheckConstraint("status IN ('draft', 'submitted', 'changes_requested', 'approved')", name="ck_creator_applications_status"),
        sa.CheckConstraint("version >= 1", name="ck_creator_applications_version"),
        sa.CheckConstraint("length(trim(display_name)) > 0", name="ck_creator_applications_name"),
    )
    op.create_index("ix_creator_applications_status_created", "creator_applications", ["status", "created_at", "id"])
    op.create_table(
        "creator_application_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("application_id", sa.String(36), sa.ForeignKey("creator_applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("event_type", sa.String(24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("application_id", "version", name="uq_creator_application_events_version"),
        sa.CheckConstraint("event_type IN ('submitted', 'approved', 'changes_requested')", name="ck_creator_application_events_type"),
    )
    op.create_index("ix_creator_application_events_application", "creator_application_events", ["application_id", "version"])


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE creator_applications, creator_application_events IN ACCESS EXCLUSIVE MODE"))
    if connection.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM creator_applications) OR EXISTS (SELECT 1 FROM creator_application_events)"
    )).scalar_one():
        raise RuntimeError("Cannot downgrade while creator application history exists")
    op.drop_index("ix_creator_application_events_application", table_name="creator_application_events")
    op.drop_table("creator_application_events")
    op.drop_index("ix_creator_applications_status_created", table_name="creator_applications")
    op.drop_table("creator_applications")
