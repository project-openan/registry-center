# SPDX-License-Identifier: Apache-2.0
"""Gauss connections can support different insert grammars on the same wire protocol."""
from contextlib import nullcontext
from unittest.mock import Mock, call

import psycopg2
import pytest

from agent_registry.broadcast.outbox import SqlOutbox
from agent_registry.persistence import gaussdb_storage
from agent_registry.persistence.gaussdb_storage import GaussDBStorage
from agent_registry.persistence.sql_queries import GAUSS_CARD_INSERT

pytestmark = pytest.mark.unit
PG_INSERT = GAUSS_CARD_INSERT + " ON CONFLICT (name, organization, owner) DO NOTHING"
NATIVE = " ON DUPLICATE KEY UPDATE NOTHING"


@pytest.fixture
def pool(monkeypatch):
    pool = Mock()
    pool.getconn.return_value.closed = False
    monkeypatch.setattr(gaussdb_storage, "ensure_pg_database", Mock())
    monkeypatch.setattr(gaussdb_storage, "build_pg_pool", Mock(return_value=pool))
    monkeypatch.setattr(gaussdb_storage, "ensure_pg_tables", Mock())
    return pool


@pytest.mark.parametrize("unsupported", [None, psycopg2.errors.SyntaxError, psycopg2.errors.FeatureNotSupported])
def test_plan_inserts_before_serving_writes(monkeypatch, pool, unsupported):
    conn = pool.getconn.return_value
    execute = conn.cursor.return_value.execute
    execute.side_effect = [unsupported, None] if unsupported else [None]
    backend = GaussDBStorage.init({})
    card = GAUSS_CARD_INSERT + NATIVE if unsupported else PG_INSERT
    delivery = NATIVE if unsupported else " ON CONFLICT (subscription_id, event_id) DO NOTHING"
    plans = [PG_INSERT, card] if unsupported else [PG_INSERT]
    assert execute.call_args_list == [call("EXPLAIN " + sql, (None,) * 16) for sql in plans]
    assert conn.rollback.call_count == pool.putconn.call_count == len(plans)
    conn.commit.assert_not_called()

    monkeypatch.setattr(backend, "find_by_key", lambda *args: None)
    monkeypatch.setattr(backend, "_get_agent_fields", lambda *args: ())
    write = Mock(return_value=0)
    monkeypatch.setattr(backend, "_execute_write", write)
    assert backend.create(Mock()) is False
    assert write.call_args.args[0] == card

    monkeypatch.setattr(backend, "transaction", nullcontext)
    monkeypatch.setattr(SqlOutbox, "_ensure_table", lambda self: None)
    box = SqlOutbox(backend)
    monkeypatch.setattr(box, "_sync_event_status", lambda *args, **kwargs: None)
    box.ensure_deliveries(Mock(event_id="id", registry_version=1), ["subscription"])
    assert write.call_args.args[0].partition(") ON ")[2] == delivery.removeprefix(" ON ")
    assert pool.getconn.call_count == len(plans)


@pytest.mark.parametrize("errors", [
    [psycopg2.errors.InsufficientPrivilege],
    [psycopg2.OperationalError],
    [psycopg2.errors.SyntaxError, psycopg2.errors.SyntaxError],
])
def test_init_fails_and_releases_pool_on_probe_error(pool, errors):
    conn = pool.getconn.return_value
    conn.cursor.return_value.execute.side_effect = errors
    with pytest.raises(errors[-1]):
        GaussDBStorage.init({})
    assert conn.rollback.call_count == pool.putconn.call_count == len(errors)
    pool.closeall.assert_called_once_with()
