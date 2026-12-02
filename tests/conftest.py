# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""
Shared pytest fixtures for storage backend tests.

Provides:
- DB connection config fixtures (PG / GaussDB / MySQL) with auto-skip when DB unavailable
- Sample AgentCard factory reused across SQLite/PG/GaussDB/MySQL test modules
"""

import os
import pytest

import psycopg2

from a2a.types import AgentCard


# ---------- Test categories (#54) ----------
# Markers are registered in pytest.ini; tests/TEST_DESIGN.md section 0 defines them.
# A file sets its default with ``pytestmark``; a test or class inside a unit file
# overrides it with ``@pytest.mark.integration``. Markers accumulate, so select unit
# tests with ``-m "not integration and not performance"``, never with ``-m unit``.

TEST_CATEGORIES = ("unit", "integration", "performance")

# Fixtures that reach a real database. A test requesting one of them, directly or
# through another fixture (``item.fixturenames`` is transitive), is integration by
# definition, whatever its file default says. ``request.getfixturevalue()`` calls are
# not visible here, so they must not be used for these fixtures; tests/
# test_test_categories.py checks that, and that every connecting fixture is listed.
REAL_DB_FIXTURES = frozenset({
    "pg_config", "gauss_config", "mysql_config",
    "postgresql_storage_config", "gauss_storage_config", "mysql_storage_config",
    "clean_pg_tables", "clean_gauss_tables", "clean_mysql_tables",
    "real_neo4j_driver",
})


def classification_errors(items):
    """Problems with the category markers of the collected tests, one line each."""
    problems = []
    for item in items:
        categories = {
            mark.name for mark in item.iter_markers() if mark.name in TEST_CATEGORIES
        }
        if not categories:
            problems.append(
                f"{item.nodeid}: no category marker (unit, integration or performance)")
        elif {"integration", "performance"} <= categories:
            problems.append(f"{item.nodeid}: marked both integration and performance")
        elif "integration" not in categories and (
                REAL_DB_FIXTURES & set(getattr(item, "fixturenames", ()))):
            problems.append(
                f"{item.nodeid}: uses a real-database fixture but lacks integration")
    return problems


MAX_REPORTED_PROBLEMS = 20


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    # Runs before -m deselection, so a missing or wrong marker cannot hide a test.
    # Collect-only runs are left alone: scripts/run_ci_shards.py counts tests with
    # ``--co`` and must always be able to; the shard runs themselves enforce this.
    if config.option.collectonly:
        return
    problems = classification_errors(items)
    if problems:
        shown = problems[:MAX_REPORTED_PROBLEMS]
        more = len(problems) - len(shown)
        raise pytest.UsageError(
            "Test classification errors (see tests/TEST_DESIGN.md section 0):\n  "
            + "\n  ".join(shown)
            + (f"\n  ... and {more} more" if more else ""))


# Model definitions live outside the repository so that no credential can be
# committed with them, so the suite cannot rely on the default path existing.
# Point it at a checked-in, secret-free set unless the caller selected a file.
os.environ.setdefault(
    'LLM_CONFIG_FILE',
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'models.yaml'),
)


# ---------- DB availability gates ----------

def _pg_available(config: dict) -> bool:
    try:
        conn = psycopg2.connect(
            host=config['host'], port=config['port'],
            database=config['database'], user=config['user'],
            password=config['password'], connect_timeout=3
        )
        conn.close()
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def pg_config():
    cfg = {
        'host': os.environ.get('PG_TEST_HOST', '127.0.0.1'),
        'port': int(os.environ.get('PG_TEST_PORT', '5432')),
        'database': os.environ.get('PG_TEST_DB', 'registry_center'),
        'user': os.environ.get('PG_TEST_USER', 'opena2a_t'),
        'password': os.environ.get('PG_TEST_PASSWORD', 'openA2A_T'),
    }
    if not _pg_available(cfg):
        pytest.skip("PostgreSQL not available, set PG_TEST_* env vars to enable")
    return cfg


@pytest.fixture(scope="session")
def gauss_config(pg_config):
    """GaussDB uses PG as protocol-compatible surrogate in CI/local."""
    return {
        'host': pg_config['host'],
        'port': pg_config['port'],
        'database': pg_config['database'],
        'user': pg_config['user'],
        'password': pg_config['password'],
    }


# ---------- storage config dicts ----------

@pytest.fixture
def postgresql_storage_config(pg_config):
    return {
        'postgresql.host': pg_config['host'],
        'postgresql.port': pg_config['port'],
        'postgresql.name': pg_config['database'],
        'postgresql.username': pg_config['user'],
        'postgresql.password': pg_config['password'],
        'postgresql.pool.min': '2',
        'postgresql.pool.max': '5',
    }


@pytest.fixture
def gauss_storage_config(gauss_config):
    return {
        'gauss.host': gauss_config['host'],
        'gauss.port': gauss_config['port'],
        'gauss.database': gauss_config['database'],
        'gauss.username': gauss_config['user'],
        'gauss.password': gauss_config['password'],
        'gauss.pool.min': '2',
        'gauss.pool.max': '5',
    }


# ---------- MySQL availability gate ----------

def _mysql_available(config: dict) -> bool:
    try:
        import pymysql
    except ImportError:
        return False
    try:
        conn = pymysql.connect(
            host=config['host'], port=config['port'],
            user=config['user'], password=config['password'],
            connect_timeout=3
        )
        conn.close()
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def mysql_config():
    cfg = {
        'host': os.environ.get('MYSQL_TEST_HOST', '127.0.0.1'),
        'port': int(os.environ.get('MYSQL_TEST_PORT', '3306')),
        'database': os.environ.get('MYSQL_TEST_DB', 'registry_center'),
        'user': os.environ.get('MYSQL_TEST_USER', 'root'),
        'password': os.environ.get('MYSQL_TEST_PASSWORD', ''),
    }
    if not _mysql_available(cfg):
        pytest.skip("MySQL not available, set MYSQL_TEST_* env vars to enable")
    return cfg


@pytest.fixture
def mysql_storage_config(mysql_config):
    return {
        'mysql.host': mysql_config['host'],
        'mysql.port': mysql_config['port'],
        'mysql.name': mysql_config['database'],
        'mysql.username': mysql_config['user'],
        'mysql.password': mysql_config['password'],
        'mysql.pool.min': '2',
        'mysql.pool.max': '5',
    }


# ---------- table cleanup (shared by PG & GaussDB tests) ----------

@pytest.fixture
def clean_pg_tables(postgresql_storage_config):
    """Truncate tables before/after test for isolation (keeps schema)."""
    from agent_registry.persistence.postgresql_storage import PostgreSQLStorage
    storage = PostgreSQLStorage.init(postgresql_storage_config)
    _truncate_all_tables(storage)
    yield storage
    _truncate_all_tables(storage)
    storage.close()


@pytest.fixture
def clean_gauss_tables(gauss_storage_config):
    """Rebuild tables with GaussDB TEXT schema for isolation.

    PG and GaussDB tests share the same PG surrogate DB but use different
    column types (JSONB vs TEXT), so we DROP and re-init to guarantee the
    correct schema on every run.
    """
    from agent_registry.persistence.gaussdb_storage import GaussDBStorage
    storage = GaussDBStorage.init(gauss_storage_config)
    _drop_all_tables(storage)
    storage._ensure_table_exists(storage.pool)
    yield storage
    _drop_all_tables(storage)
    storage.close()


@pytest.fixture
def clean_mysql_tables(mysql_storage_config):
    """Rebuild tables for isolation (drop + recreate all registry tables)."""
    from agent_registry.persistence.mysql_storage import MySQLStorage
    storage = MySQLStorage.init(mysql_storage_config)
    _drop_all_mysql_tables(storage)
    storage._ensure_table_exists(storage.pool)
    yield storage
    _drop_all_mysql_tables(storage)
    storage.close()


def _drop_all_mysql_tables(storage):
    conn = storage._acquire_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('SET FOREIGN_KEY_CHECKS=0')
            for table in ('agent_card', 'tag', 'agent_health', 'agent_health_history',
                          'registry_events', 'subscriptions'):
                cur.execute(f'DROP TABLE IF EXISTS {table}')
            cur.execute('SET FOREIGN_KEY_CHECKS=1')
    finally:
        storage._release_conn(conn)


def _truncate_all_tables(storage):
    conn = storage._acquire_conn()
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute('TRUNCATE TABLE agent_card CASCADE')
            cur.execute('TRUNCATE TABLE tag CASCADE')
    except Exception:
        pass
    finally:
        storage._release_conn(conn)


def _drop_all_tables(storage):
    conn = storage._acquire_conn()
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute('DROP TABLE IF EXISTS agent_card CASCADE')
            cur.execute('DROP TABLE IF EXISTS tag CASCADE')
    finally:
        storage._release_conn(conn)


# ---------- sample data ----------

@pytest.fixture
def make_agent():
    def _make(name="test_agent", org="test_org", version="1.0.0"):
        return AgentCard(
            name=name,
            provider={"organization": org, "url": "https://test.com"},
            description=f"Test agent {name}",
            version=version,
            skills=[]
        )
    return _make
