"""Add local accounts, sessions, and project ownership."""

from alembic import op

revision = "20261214_accounts"
down_revision = "20261121_ingestion_rules"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE TABLE users (id uuid PRIMARY KEY, email text NOT NULL UNIQUE, name text NOT NULL, password_hash text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp())")
    op.execute("CREATE TABLE user_sessions (token_hash text PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at timestamptz NOT NULL)")
    op.execute("CREATE INDEX idx_user_sessions_user ON user_sessions(user_id)")
    op.execute("CREATE TABLE auth_login_attempts (identity_hash text PRIMARY KEY, attempts integer NOT NULL, expires_at timestamptz NOT NULL)")
    op.execute("ALTER TABLE projects ADD COLUMN owner_id uuid REFERENCES users(id)")
    op.execute("CREATE INDEX idx_projects_owner ON projects(owner_id)")


def downgrade():
    op.execute("DROP INDEX idx_projects_owner")
    op.execute("ALTER TABLE projects DROP COLUMN owner_id")
    op.execute("DROP TABLE user_sessions")
    op.execute("DROP TABLE auth_login_attempts")
    op.execute("DROP TABLE users")
