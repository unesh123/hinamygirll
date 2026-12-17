"""Canonical ordered run journal, effects and approval persistence."""
from alembic import op
from hinaa_api.runs.migrations import upgrade_runs

revision = "0002_canonical_runs"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

def upgrade():
    upgrade_runs(op.get_bind().engine)

def downgrade():
    raise NotImplementedError("Canonical run data is preserved; downgrade requires an explicit export.")
