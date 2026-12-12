# SPDX-License-Identifier: Apache-2.0
"""The Gauss driver supports distinct duplicate-insert syntaxes on the same wire protocol."""
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from agent_registry.broadcast.outbox import SqlOutbox
from agent_registry.persistence.gaussdb_storage import GaussDBStorage


@pytest.mark.unit
@pytest.mark.parametrize("version, expected", [
    ("(openGauss 5.0.0 build a07d57c3)", "ON DUPLICATE KEY UPDATE NOTHING"),
    ("PostgreSQL 16.3", "ON CONFLICT"),
])
def test_duplicate_inserts_keep_card_and_delivery_state(monkeypatch, version, expected):
    backend = GaussDBStorage(Mock())
    probe = Mock(return_value=(version,))
    monkeypatch.setattr(backend, "_execute_read_one", probe)
    monkeypatch.setattr(backend, "find_by_key", lambda *args: None)
    monkeypatch.setattr(backend, "_get_agent_fields", lambda *args: ())
    write = Mock(return_value=0)
    monkeypatch.setattr(backend, "_execute_write", write)
    assert backend.create(Mock()) is False
    assert expected in write.call_args.args[0]

    monkeypatch.setattr(backend, "transaction", nullcontext)
    monkeypatch.setattr(SqlOutbox, "_ensure_table", lambda self: None)
    box = SqlOutbox(backend)
    monkeypatch.setattr(box, "_sync_event_status", lambda *args, **kwargs: None)
    box.ensure_deliveries(Mock(event_id="id", registry_version=1), ["subscription"])
    assert expected in write.call_args.args[0]
    probe.assert_called_once_with("SELECT version()")
