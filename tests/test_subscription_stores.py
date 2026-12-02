# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Subscription persistence: memory, JSON-file, and SQL-backed stores.

The three stores must round-trip subscriptions identically (id assignment,
filters, secrets, delete semantics) and a corrupt file must degrade to an
empty store instead of crashing startup. SQLite stands in for the SQL
dialects (PostgreSQL/GaussDB/MySQL share the statement shapes).
"""

import json

import pytest

from agent_registry.broadcast.subscriptions import (
    FileSubscriptionStore,
    MemorySubscriptionStore,
    SqlSubscriptionStore,
    Subscription,
)
from agent_registry.persistence.sqlite_storage import SQLiteStorage

pytestmark = pytest.mark.unit


def test_memory_store_close_is_a_no_op():
    store = MemorySubscriptionStore()
    store.close()  # must not raise


class TestFileSubscriptionStore:
    def test_create_get_list_delete_round_trip(self, tmp_path):
        store = FileSubscriptionStore(str(tmp_path / "subs.json"))
        created = store.create(Subscription("", "https://a.example.com/hook",
                                            event_types=["AGENT_REGISTERED"],
                                            organizations=["OrgA"], secret="s3cr3t"))

        assert created.subscription_id.startswith("sub_")
        assert store.get(created.subscription_id).callback_url == "https://a.example.com/hook"
        assert store.get(created.subscription_id).secret == "s3cr3t"
        assert [s.subscription_id for s in store.list_all()] == [created.subscription_id]

        assert store.delete(created.subscription_id) is True
        assert store.get(created.subscription_id) is None
        assert store.list_all() == []
        # deleting an unknown id is a reported no-op
        assert store.delete(created.subscription_id) is False

    def test_subscriptions_survive_a_restart(self, tmp_path):
        path = str(tmp_path / "subs.json")
        store = FileSubscriptionStore(path)
        created = store.create(Subscription("", "https://a.example.com/hook",
                                            organizations=["OrgA"]))

        restarted = FileSubscriptionStore(path)
        loaded = restarted.get(created.subscription_id)
        assert loaded.callback_url == "https://a.example.com/hook"
        assert loaded.organizations == ["OrgA"]

    def test_corrupt_file_degrades_to_empty_store(self, tmp_path):
        path = tmp_path / "subs.json"
        path.write_text("{not json at all", encoding="utf-8")

        store = FileSubscriptionStore(str(path))

        assert store.list_all() == []


class TestSqlSubscriptionStore:
    @pytest.fixture
    def store(self, tmp_path):
        storage = SQLiteStorage.init({"sqlite.path": str(tmp_path / "registry.db")})
        try:
            yield SqlSubscriptionStore(storage)
        finally:
            storage.close()

    def test_create_get_list_delete_round_trip(self, store):
        created = store.create(Subscription("", "https://a.example.com/hook",
                                            event_types=["AGENT_REGISTERED"],
                                            tags=["critical"], secret="s3cr3t"))

        assert created.subscription_id.startswith("sub_")
        loaded = store.get(created.subscription_id)
        assert loaded.callback_url == "https://a.example.com/hook"
        assert loaded.event_types == ["AGENT_REGISTERED"]
        assert loaded.tags == ["critical"]
        assert loaded.secret == "s3cr3t"
        assert [s.subscription_id for s in store.list_all()] == [created.subscription_id]

        assert store.delete(created.subscription_id) is True
        assert store.get(created.subscription_id) is None
        # deleting an unknown id is a reported no-op
        assert store.delete("sub_unknown") is False

    def test_get_unknown_subscription_returns_none(self, store):
        assert store.get("sub_unknown") is None

    def test_filters_without_optional_fields_round_trip(self, store):
        created = store.create(Subscription("", "https://a.example.com/hook"))
        loaded = store.get(created.subscription_id)
        assert loaded.event_types is None
        assert loaded.organizations is None
        assert loaded.tags is None
