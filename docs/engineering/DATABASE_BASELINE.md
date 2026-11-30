# HINA Database Baseline (`feat/hina-upstream-integration`)

## Engine & Connection Layer (`apps/api/hinaa_api/persistence/db.py`)
- Supported drivers: `postgresql+psycopg://` (pooled with `QueuePool`, `pool_pre_ping=True`, `HINAA_DB_POOL_SIZE`, `HINAA_DB_MAX_OVERFLOW`, `HINAA_DB_POOL_RECYCLE`, `HINAA_DB_POOL_TIMEOUT`) and `sqlite+pysqlite://` (WAL + `PRAGMA foreign_keys=ON` + `PRAGMA busy_timeout=15000`).
- Current local `.env.local` scheme observed: `sqlite+pysqlite`. No remote production PostgreSQL database was modified or migrated.

## Migration Inventory (`apps/api/hinaa_api/persistence/migrations.py`)
- Total registered migrations: **19** (`0001` through `0019`), ending at `("0019", "exact_message_archives", _migration_0019_exact_message_archives)`.
- Postgres advisory lock ID: `_PG_MIGRATION_LOCK_ID = 7_304_118_001`.
- Upstream isolation guarantee: **Zero schema alterations** to HINA SQLAlchemy tables or `MIGRATIONS` were made. LibreChat uses its own isolated MongoDB + RAG containers (`../hina-upstream-sources/librechat/docker-compose.yml`).
- Production note: To inspect applied schema versions on a production PostgreSQL instance without side effects, use a read-only DB admin query against `schema_migrations` (`SELECT version, name, applied_at FROM schema_migrations`) rather than invoking `get_migration_status` against live prod.
