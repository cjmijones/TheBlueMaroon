from alembic import op
import sqlalchemy as sa


revision = "9f5b2d0c4e13"
down_revision = "8e4a1c9b3d02"
branch_labels = None
depends_on = None
MAX_UNITS = 10**78 - 1


def upgrade() -> None:
    op.create_table(
        "journal_assets",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("decimals", sa.Integer(), nullable=False),
        sa.CheckConstraint("length(trim(id)) > 0", name="ck_journal_assets_id"),
        sa.CheckConstraint("decimals BETWEEN 0 AND 255", name="ck_journal_assets_decimals"),
    )
    op.create_table(
        "journal_accounts",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("asset_id", sa.String(128), sa.ForeignKey("journal_assets.id", ondelete="RESTRICT"), nullable=False),
        sa.CheckConstraint("length(trim(id)) > 0", name="ck_journal_accounts_id"),
    )
    op.create_table(
        "journals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("event_key", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("reference", sa.String(200), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("sealed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_key", name="uq_journals_event_key"),
        sa.CheckConstraint("id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'", name="ck_journals_id"),
        sa.CheckConstraint("length(trim(event_key)) > 0", name="ck_journals_event_key"),
        sa.CheckConstraint("length(trim(event_type)) > 0", name="ck_journals_event_type"),
        sa.CheckConstraint("length(trim(reference)) > 0", name="ck_journals_reference"),
        sa.CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="ck_journals_request_hash"),
    )
    op.create_table(
        "journal_entries",
        sa.Column("journal_id", sa.String(36), sa.ForeignKey("journals.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("account_id", sa.String(128), sa.ForeignKey("journal_accounts.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("units", sa.Numeric(), nullable=False),
        sa.CheckConstraint(f"units <> 0 AND units = trunc(units) AND units >= -{MAX_UNITS} AND units <= {MAX_UNITS}", name="ck_journal_entries_units"),
    )
    op.execute("""
        CREATE FUNCTION journal_reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'journal records are immutable' USING ERRCODE = '23000';
        END;
        $$
    """)
    op.execute("""
        CREATE FUNCTION journal_guard_header() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'journal headers cannot be deleted' USING ERRCODE = '23000';
            END IF;
            IF OLD.sealed OR NEW.sealed IS NOT TRUE OR
               ROW(NEW.id, NEW.event_key, NEW.event_type, NEW.reference, NEW.request_hash, NEW.created_at)
               IS DISTINCT FROM ROW(OLD.id, OLD.event_key, OLD.event_type, OLD.reference, OLD.request_hash, OLD.created_at) THEN
                RAISE EXCEPTION 'journal headers can only be sealed once' USING ERRCODE = '23000';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE FUNCTION journal_guard_entry_insert() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE is_sealed boolean;
        BEGIN
            SELECT sealed INTO is_sealed FROM journals WHERE id = NEW.journal_id FOR UPDATE;
            IF NOT FOUND OR is_sealed THEN
                RAISE EXCEPTION 'entries require an unsealed journal' USING ERRCODE = '23000';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE FUNCTION journal_check_complete() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE is_sealed boolean;
        DECLARE line_count bigint;
        BEGIN
            SELECT sealed INTO is_sealed FROM journals WHERE id = NEW.id;
            IF NOT FOUND OR NOT is_sealed THEN
                RAISE EXCEPTION 'journal must be sealed before commit' USING ERRCODE = '23000';
            END IF;
            SELECT count(*) INTO line_count FROM journal_entries WHERE journal_id = NEW.id;
            IF line_count < 2 OR line_count > 1000 THEN
                RAISE EXCEPTION 'journal must contain between 2 and 1000 entries' USING ERRCODE = '23000';
            END IF;
            IF EXISTS (
                SELECT 1 FROM journal_entries e JOIN journal_accounts a ON a.id = e.account_id
                WHERE e.journal_id = NEW.id GROUP BY a.asset_id HAVING sum(e.units) <> 0
            ) THEN
                RAISE EXCEPTION 'journal must balance by asset' USING ERRCODE = '23000';
            END IF;
            RETURN NULL;
        END;
        $$
    """)
    for table in ("journal_assets", "journal_accounts"):
        op.execute(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION journal_reject_mutation()")
    op.execute("CREATE TRIGGER journals_guard BEFORE UPDATE OR DELETE ON journals FOR EACH ROW EXECUTE FUNCTION journal_guard_header()")
    op.execute("CREATE TRIGGER journal_entries_insert_guard BEFORE INSERT ON journal_entries FOR EACH ROW EXECUTE FUNCTION journal_guard_entry_insert()")
    op.execute("CREATE TRIGGER journal_entries_immutable BEFORE UPDATE OR DELETE ON journal_entries FOR EACH ROW EXECUTE FUNCTION journal_reject_mutation()")
    op.execute("CREATE CONSTRAINT TRIGGER journals_complete AFTER INSERT OR UPDATE ON journals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION journal_check_complete()")
    for table in ("journal_assets", "journal_accounts", "journals", "journal_entries"):
        op.execute(f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} FOR EACH STATEMENT EXECUTE FUNCTION journal_reject_mutation()")


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE journal_assets, journal_accounts, journals, journal_entries IN ACCESS EXCLUSIVE MODE"))
    if connection.execute(sa.text("SELECT EXISTS (SELECT 1 FROM journals) OR EXISTS (SELECT 1 FROM journal_entries) OR EXISTS (SELECT 1 FROM journal_accounts) OR EXISTS (SELECT 1 FROM journal_assets)")).scalar_one():
        raise RuntimeError("Cannot downgrade while journal history or asset configuration exists")
    op.drop_table("journal_entries")
    op.drop_table("journals")
    op.drop_table("journal_accounts")
    op.drop_table("journal_assets")
    op.execute("DROP FUNCTION journal_check_complete()")
    op.execute("DROP FUNCTION journal_guard_entry_insert()")
    op.execute("DROP FUNCTION journal_guard_header()")
    op.execute("DROP FUNCTION journal_reject_mutation()")
