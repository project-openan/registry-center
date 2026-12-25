# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""The agent-card name filter matches ``%`` and ``_`` literally on SQL backends.

LIKE treats ``%`` and ``_`` as wildcards, so ``?name=_`` used to return every
card on SQLite while the file backend matched literally. Every name query now
escapes them with ``!`` and declares ``ESCAPE '!'``.
"""

import pytest
from a2a.types import AgentCard

from agent_registry.persistence.sql_backend import like_contains
from agent_registry.persistence.sql_queries import (
    GaussDBQueries, MySQLQueries, PostgreSQLQueries, SQLiteQueries,
)
from agent_registry.persistence.sqlite_storage import SQLiteStorage

pytestmark = pytest.mark.unit


def _card(name):
    return AgentCard(
        name=name,
        provider={"organization": "like-org", "url": "https://example.test"},
        description="Agent used by LIKE escaping tests",
        version="1.0.0",
        capabilities={"streaming": False},
        supported_interfaces=[{"url": "https://example.test/a2a", "protocol_binding": "JSONRPC"}],
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[],
    )


@pytest.mark.parametrize("text, pattern", [
    ("alpha", "%alpha%"),
    ("_", "%!_%"),
    ("100%", "%100!%%"),
    ("a!b", "%a!!b%"),
    ("!_%", "%!!!_!%%"),
])
def test_like_contains_escapes_wildcards_and_the_escape_character(text, pattern):
    assert like_contains(text) == pattern


@pytest.mark.parametrize("queries", [PostgreSQLQueries, SQLiteQueries, GaussDBQueries, MySQLQueries])
def test_every_dialect_name_query_declares_the_escape_character(queries):
    assert "ESCAPE '!'" in queries.FIND_BY_NAME.value


@pytest.fixture
def storage(tmp_path):
    storage = SQLiteStorage.init({"sqlite.path": str(tmp_path / "agents.db")})
    for name in ("alpha", "beta_agent", "rate100%", "bang!agent"):
        assert storage.create(_card(name)) is True
    yield storage
    storage.close()


@pytest.mark.parametrize("query, expected", [
    ("_", ["beta_agent"]),
    ("%", ["rate100%"]),
    ("!", ["bang!agent"]),
    ("t_g", []),
    ("ALPHA", ["alpha"]),
])
def test_sqlite_name_filters_match_wildcards_literally(storage, query, expected):
    assert sorted(r.agent_card.name for r in storage.find_records(name=query)) == expected
    assert sorted(card.name for card in storage.find_by_name(query)) == expected
