"""SQLite resource lifetime and committed policy state, independent of PG routing."""

from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest
from hinaa_api.security import store as store_module
from hinaa_api.security.store import SecurityStore


@pytest.fixture
def sqlite_only(monkeypatch):
    # This module tests the SQLite branch. The existing security suite also
    # exercises the PG adapter in the Postgres CI job.
    monkeypatch.setattr(store_module.sqlcompat, "pg_target", lambda *a, **kw: None)


def revoke(store, index):
    store.add_revocation(str(index), "user", "user-" + str(index), "t1", "test", "owner")


def test_one_connection_preserves_settings_and_closes_explicitly(
    sqlite_only, monkeypatch, tmp_path
):
    opened = []
    original = sqlite3.connect

    def connect(*a, **kw):
        value = original(*a, **kw)
        opened.append(value)
        return value

    monkeypatch.setattr(store_module.sqlite3, "connect", connect)
    store = SecurityStore(tmp_path / "security.db")
    for _ in range(100):
        assert not store.is_revoked("user", "unknown")
        assert store.get_latest_audit_event() is None
    assert len(opened) == 1
    connection = opened[0]
    assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert connection.execute("PRAGMA synchronous").fetchone()[0] == 1
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    store.close()
    store.close()
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")
    with pytest.raises(RuntimeError, match="closed"):
        store.is_revoked("user", "unknown")
    assert len(opened) == 1


def test_failed_transaction_does_not_poison_reused_connection(sqlite_only, tmp_path):
    path = tmp_path / "security.db"
    store = SecurityStore(path)
    try:
        revoke(store, 1)
        with pytest.raises(sqlite3.IntegrityError):
            store.add_revocation("1", "user", "must-not-persist", "t1", "test", "owner")
        assert not store.is_revoked("user", "must-not-persist")
        assert store.is_revoked("user", "user-1")
        revoke(store, 2)
    finally:
        store.close()
    reopened = SecurityStore(path)
    try:
        assert reopened.is_revoked("user", "user-1")
        assert reopened.is_revoked("user", "user-2")
        assert len(reopened.list_revocations()) == 2
    finally:
        reopened.close()


def test_connection_is_serialized_across_threads(sqlite_only, tmp_path):
    store = SecurityStore(tmp_path / "security.db")
    try:

        def write_and_read(index):
            revoke(store, index)
            return store.is_revoked("user", "user-" + str(index))

        with ThreadPoolExecutor(max_workers=8) as workers:
            assert all(workers.map(write_and_read, range(128)))
        assert len(store.list_revocations()) == 128
    finally:
        store.close()
