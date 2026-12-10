"""Save the process diagram with its assistant message."""

from alembic import op

revision = "20261210_process_graph_messages"
down_revision = "20261121_ingestion_rules"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE messages ADD COLUMN process_graph jsonb")


def downgrade():
    op.execute("ALTER TABLE messages DROP COLUMN process_graph")
