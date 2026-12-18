"""Preserve personal memory while adding hybrid metadata and persistent layers."""

from alembic import op
from hinaa_api.memory.migrations import upgrade_memory

revision = "0003_unified_memory"
down_revision = "0002_canonical_runs"
branch_labels = None
depends_on = None


def upgrade():
    upgrade_memory(op.get_bind().engine)


def downgrade():
    raise NotImplementedError("Memory records are preserved; export before a deliberate downgrade.")
