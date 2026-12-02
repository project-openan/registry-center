# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the shared psycopg2 bootstrap helpers.

No real database is involved: ``psycopg2.connect`` is stubbed at the helper's
boundary and a fake pool/connection records the executed statements, so the
tests protect the bootstrap contract (auto-commit handling, DDL sequence,
connection hygiene) that both the PostgreSQL and GaussDB backends rely on.
"""

from unittest.mock import MagicMock, patch

import pytest
from psycopg2 import sql as pg_sql

from agent_registry.persistence import connection
from agent_registry.persistence.sql_queries import PostgreSQLQueries

pytestmark = pytest.mark.unit

SHARED_DDL = (
    PostgreSQLQueries.CREATE_TABLE.value,
    PostgreSQLQueries.ADD_COLUMN_STATUS.value,
    PostgreSQLQueries.ADD_COLUMN_TAGS.value,
    PostgreSQLQueries.ADD_COLUMN_OWNER.value,
    PostgreSQLQueries.ADD_COLUMN_LAYER.value,
    PostgreSQLQueries.NORMALIZE_LAYER.value,
    PostgreSQLQueries.DROP_OLD_UNIQUE_INDEX.value,
    PostgreSQLQueries.CREATE_OWNER_UNIQUE_INDEX.value,
    PostgreSQLQueries.CREATE_INDEX_ORG.value,
    PostgreSQLQueries.CREATE_INDEX_NAME.value,
    PostgreSQLQueries.CREATE_INDEX_STATUS.value,
    PostgreSQLQueries.CREATE_INDEX_OWNER.value,
    PostgreSQLQueries.CREATE_INDEX_LAYER.value,
)


class FakeCursor:
    def __init__(self, results=None, fail_on=None):
        self.statements = []
        self.params = []
        self._results = list(results or [])
        self._fail_on = fail_on

    def execute(self, statement, *args):
        if self._fail_on is not None and len(self.statements) == self._fail_on:
            raise RuntimeError(f'ddl failed at statement #{len(self.statements)}')
        self.statements.append(statement)
        self.params.append(args)

    def fetchone(self):
        return self._results.pop(0) if self._results else None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.autocommit = None
        self.close_calls = 0

    def cursor(self):
        return self._cursor

    def close(self):
        self.close_calls += 1


class FakePool:
    def __init__(self, connection):
        self._connection = connection
        self.put_calls = []

    def getconn(self):
        return self._connection

    def putconn(self, conn):
        self.put_calls.append(conn)


@pytest.fixture
def fake_connect():
    """Stub psycopg2.connect; tests configure the returned FakeConnection."""
    with patch('agent_registry.persistence.connection.psycopg2.connect') as connect:
        yield connect


def _connecting_cursor(fetch_results=None):
    return FakeCursor(results=fetch_results)


def test_ensure_pg_database_creates_missing_database(fake_connect):
    cursor = _connecting_cursor(fetch_results=[None])
    conn = FakeConnection(cursor)
    fake_connect.return_value = conn

    connection.ensure_pg_database('db.host', 5432, 'registry_center', 'user', 'secret')

    # Maintenance connection always targets the 'postgres' database...
    assert fake_connect.call_args.kwargs['database'] == 'postgres'
    # ...runs in auto-commit (CREATE DATABASE cannot run in a transaction)...
    assert conn.autocommit is True
    # ...checks existence first and only then creates the missing database,
    # with the name passed through sql.Identifier (injection-safe composition).
    assert cursor.statements[0].startswith('SELECT 1 FROM pg_database')
    expected_create = pg_sql.SQL('CREATE DATABASE {}').format(pg_sql.Identifier('registry_center'))
    assert cursor.statements[1] == expected_create
    assert conn.close_calls == 1


def test_ensure_pg_database_skips_existing_database(fake_connect):
    cursor = _connecting_cursor(fetch_results=[('registry_center',)])
    conn = FakeConnection(cursor)
    fake_connect.return_value = conn

    connection.ensure_pg_database('db.host', 5432, 'registry_center', 'user', 'secret')

    assert len(cursor.statements) == 1  # existence probe only, no CREATE
    assert conn.close_calls == 1


def test_ensure_pg_database_closes_connection_when_ddl_fails(fake_connect):
    cursor = FakeCursor(fail_on=1)  # the CREATE DATABASE statement explodes
    conn = FakeConnection(cursor)
    fake_connect.return_value = conn

    with pytest.raises(RuntimeError, match='ddl failed'):
        connection.ensure_pg_database('db.host', 5432, 'registry_center', 'user', 'secret')

    assert conn.close_calls == 1  # no leaked maintenance connection


def test_build_pg_pool_forwards_connection_parameters():
    with patch('agent_registry.persistence.connection.pool.ThreadedConnectionPool') as pool_cls:
        result = connection.build_pg_pool(
            'db.host', 5432, 'registry_center', 'user', 'secret',
            min_size=2, max_size=5, connect_timeout=7)

    assert result is pool_cls.return_value
    kwargs = pool_cls.call_args.kwargs
    assert kwargs['minconn'] == 2
    assert kwargs['maxconn'] == 5
    assert kwargs['host'] == 'db.host'
    assert kwargs['port'] == 5432
    assert kwargs['database'] == 'registry_center'
    assert kwargs['user'] == 'user'
    assert kwargs['password'] == 'secret'
    assert kwargs['connect_timeout'] == 7  # startup must never hang forever


def test_ensure_pg_tables_runs_shared_ddl_extras_and_history_ddl():
    cursor = FakeCursor()
    pool = FakePool(FakeConnection(cursor))

    connection.ensure_pg_tables(
        pool, PostgreSQLQueries, extra_statements=('CREATE EXTENSION IF NOT EXISTS pg_trgm',))

    tag_and_history = (
        PostgreSQLQueries.CREATE_TAG_TABLE.value,
        PostgreSQLQueries.CREATE_TAG_INDEX_NAME.value,
        PostgreSQLQueries.CREATE_STATUS_HISTORY_TABLE.value,
        PostgreSQLQueries.CREATE_STATUS_HISTORY_INDEX.value,
    )
    assert cursor.statements == list(SHARED_DDL) + [
        'CREATE EXTENSION IF NOT EXISTS pg_trgm', *tag_and_history]
    # Bootstrap connection is returned to the pool with auto-commit restored
    # so later registry transactions behave normally.
    assert pool.put_calls == [pool._connection]
    assert pool._connection.autocommit is False


def test_ensure_pg_tables_restores_autocommit_when_ddl_fails():
    cursor = FakeCursor(fail_on=3)
    conn = FakeConnection(cursor)
    pool = FakePool(conn)

    with pytest.raises(RuntimeError, match='ddl failed'):
        connection.ensure_pg_tables(pool, PostgreSQLQueries)

    assert pool.put_calls == [conn]
    assert conn.autocommit is False
