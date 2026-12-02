# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Per-subscriber delivery state in the outbox (the R3 finding).

The outbox used to keep one `status` per *event* and the dispatcher wrote it once
per batch. With two subscriptions that meant the first to finish decided that the
other was done: a slow subscriber's event was marked `dispatched` (so recovery
skipped it and cleanup could prune it) and a fast subscriber's success could be
overwritten by another's failure. Each (subscription, event) pair now has its own
row, and the event-level status is only the fold of those rows.

The same contract is asserted for all three persistence modes; SQLite stands in
for the SQL dialects (PostgreSQL/GaussDB/MySQL share this code path, only the
connection and query text differ and stay unverified here).
"""

import asyncio
import json
import threading

import httpx
import pytest

from agent_registry.broadcast.events import EventType, build_event
from agent_registry.broadcast.dispatcher import WebhookDispatcher
from agent_registry.broadcast.outbox import FileOutbox, MemoryOutbox, SqlOutbox
from agent_registry.broadcast.subscriptions import MemorySubscriptionStore, Subscription
from agent_registry.persistence.sqlite_storage import SQLiteStorage

pytestmark = pytest.mark.unit


def _event(name="a1", organization="org1"):
    return build_event(EventType.AGENT_REGISTERED,
                       {"name": name, "organization": organization}, 0)


@pytest.fixture(params=["memory", "file", "sqlite"])
def outbox(request, tmp_path):
    if request.param == "memory":
        yield MemoryOutbox()
    elif request.param == "file":
        yield FileOutbox(str(tmp_path / "events.jsonl"))
    else:
        storage = SQLiteStorage.init({"sqlite.path": str(tmp_path / "registry.db")})
        try:
            yield SqlOutbox(storage)
        finally:
            storage.close()


# ---------- the contract, identical across persistence modes ----------

def test_two_subscribers_are_tracked_independently(outbox):
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, ["sub-a", "sub-b"])

    assert outbox.mark_delivery("sub-a", event.event_id, "dispatched") is True

    assert outbox.delivery_status(event.event_id, "sub-a") == "dispatched"
    assert outbox.delivery_status(event.event_id, "sub-b") == "pending"
    # The slow subscriber still owns the event...
    assert [e.event_id for e in outbox.list_pending_for("sub-b")] == [event.event_id]
    assert outbox.list_pending_for("sub-a") == []
    # ...and the event is not considered done just because one subscriber is.
    assert [e.event_id for e in outbox.list_pending()] == [event.event_id]


def test_event_is_terminal_only_when_every_subscriber_is_done(outbox):
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, ["sub-a", "sub-b"])

    outbox.mark_delivery("sub-a", event.event_id, "dispatched")
    outbox.mark_delivery("sub-b", event.event_id, "delivery_failed")

    assert outbox.list_pending() == []
    assert outbox.list_pending_for("sub-a") == []
    assert outbox.list_pending_for("sub-b") == []
    # A failure anywhere keeps the event visible as failed for /changes consumers.
    assert outbox.list_after(0, 10)[0].status == "delivery_failed"


def test_ensure_deliveries_is_idempotent(outbox):
    event = outbox.append(_event())

    outbox.ensure_deliveries(event, ["sub-a"])
    outbox.ensure_deliveries(event, ["sub-a"])

    assert outbox.delivery_status(event.event_id, "sub-a") == "pending"
    assert len(outbox.list_pending_for("sub-a")) == 1


def test_marking_an_unknown_pair_falls_back_to_the_event_status(outbox):
    """Callers that drive the outbox without subscriptions keep old behaviour."""
    event = outbox.append(_event())

    assert outbox.mark_delivery("sub-a", event.event_id, "dispatched") is True

    assert outbox.delivery_status(event.event_id, "sub-a") is None
    assert outbox.list_pending() == []


def test_event_that_matches_no_subscriber_does_not_stay_pending(outbox):
    """A skipped-only event is terminal, otherwise it would never be pruned."""
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, [], ["sub-a"])

    assert outbox.delivery_status(event.event_id, "sub-a") == "skipped"
    assert outbox.list_pending() == []
    assert outbox.list_after(0, 10)[0].status == "abandoned"


def test_cleanup_keeps_events_a_subscriber_still_owes(outbox):
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, ["sub-a", "sub-b"])
    outbox.mark_delivery("sub-a", event.event_id, "dispatched")

    assert outbox.cleanup(-1, active_subscription_ids=["sub-a", "sub-b"]) == 0
    assert [e.event_id for e in outbox.list_pending()] == [event.event_id]

    outbox.mark_delivery("sub-b", event.event_id, "dispatched")
    assert outbox.cleanup(-1, active_subscription_ids=["sub-a", "sub-b"]) == 1
    assert outbox.list_after(0, 10) == []


def test_cleanup_prunes_deliveries_of_vanished_subscriptions(outbox):
    """A subscription deleted while the process was down must not pin events."""
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, ["sub-a", "sub-gone"])
    outbox.mark_delivery("sub-a", event.event_id, "dispatched")

    assert outbox.cleanup(-1, active_subscription_ids=["sub-a"]) == 1
    assert outbox.list_after(0, 10) == []
    assert outbox.delivery_status(event.event_id, "sub-gone") is None


def test_dropping_a_subscription_releases_its_events(outbox):
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, ["sub-a", "sub-b"])
    outbox.mark_delivery("sub-a", event.event_id, "dispatched")

    assert outbox.drop_deliveries("sub-b") == 1

    assert outbox.delivery_status(event.event_id, "sub-b") is None
    assert outbox.list_pending() == []
    assert outbox.list_after(0, 10)[0].status == "dispatched"


def test_file_mode_keeps_the_ledger_across_a_restart(tmp_path):
    path = str(tmp_path / "events.jsonl")
    outbox = FileOutbox(path)
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, ["sub-a", "sub-b"])
    outbox.mark_delivery("sub-a", event.event_id, "dispatched")

    restarted = FileOutbox(path)

    assert restarted.delivery_status(event.event_id, "sub-a") == "dispatched"
    assert restarted.delivery_status(event.event_id, "sub-b") == "pending"
    assert [e.event_id for e in restarted.list_pending_for("sub-b")] == [event.event_id]
    # The next line must be valid JSONL, not a partially written record.
    with open(path + ".deliveries", "r", encoding="utf-8") as f:
        for line in f:
            json.loads(line)


def test_sql_mode_persists_the_ledger_across_a_restart(tmp_path):
    path = str(tmp_path / "registry.db")
    storage = SQLiteStorage.init({"sqlite.path": path})
    try:
        outbox = SqlOutbox(storage)
        event = outbox.append(_event())
        outbox.ensure_deliveries(event, ["sub-a", "sub-b"])
        outbox.mark_delivery("sub-a", event.event_id, "dispatched")
        outbox.mark_delivery("sub-b", event.event_id, "delivery_failed")
    finally:
        storage.close()

    storage2 = SQLiteStorage.init({"sqlite.path": path})
    try:
        reopened = SqlOutbox(storage2)
        assert reopened.delivery_status(event.event_id, "sub-a") == "dispatched"
        assert reopened.delivery_status(event.event_id, "sub-b") == "delivery_failed"
        assert reopened.list_pending() == []
    finally:
        storage2.close()


# ---------- dispatcher ----------

def _allow_hosts(monkeypatch, hosts):
    monkeypatch.setattr('agent_registry.broadcast.callback_policy.get_conf',
                        lambda: {'broadcast.callback.allowlist': ",".join(hosts)})


@pytest.mark.asyncio
async def test_slow_subscriber_survives_a_fast_subscriber(monkeypatch):
    _allow_hosts(monkeypatch, ["a.example.com", "b.example.com"])

    def handler(request: httpx.Request) -> httpx.Response:
        # `b` is down, `a` is healthy: only their own delivery state may change.
        return httpx.Response(200 if request.url.host == "a.example.com" else 500)

    store = MemorySubscriptionStore()
    fast = store.create(Subscription("", "https://a.example.com/hook"))
    slow = store.create(Subscription("", "https://b.example.com/hook"))
    outbox = MemoryOutbox()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dispatcher = WebhookDispatcher(store, outbox, client=client, debounce_window=0.01,
                                   max_events_per_second=1000.0, max_retries=0,
                                   backoff_base=0.01, backoff_max=0.02, webhook_timeout=1.0)
    dispatcher.add_subscription(fast)
    dispatcher.add_subscription(slow)

    event = outbox.append(build_event(EventType.AGENT_REGISTERED,
                                      {"name": "a1", "organization": "org1"}, 0))
    dispatcher.submit(event)
    assert outbox.delivery_status(event.event_id, fast.subscription_id) == "pending"

    dispatcher._flush_buffers()
    await dispatcher._process_batch(fast.subscription_id,
                                    dispatcher._workers[fast.subscription_id].queue.get_nowait())
    await dispatcher._process_batch(slow.subscription_id,
                                    dispatcher._workers[slow.subscription_id].queue.get_nowait())

    assert outbox.delivery_status(event.event_id, fast.subscription_id) == "dispatched"
    assert outbox.delivery_status(event.event_id, slow.subscription_id) == "delivery_failed"
    assert outbox.list_pending() == []
    await dispatcher.stop()


@pytest.mark.asyncio
async def test_recover_only_replays_what_each_subscriber_still_owes(monkeypatch):
    _allow_hosts(monkeypatch, ["a.example.com", "b.example.com"])

    store = MemorySubscriptionStore()
    fast = store.create(Subscription("", "https://a.example.com/hook"))
    slow = store.create(Subscription("", "https://b.example.com/hook"))
    outbox = MemoryOutbox()
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    dispatcher = WebhookDispatcher(store, outbox, client=client, debounce_window=0.01,
                                   max_events_per_second=1000.0)
    dispatcher.add_subscription(fast)
    dispatcher.add_subscription(slow)

    event = outbox.append(build_event(EventType.AGENT_REGISTERED,
                                      {"name": "a1", "organization": "org1"}, 0))
    dispatcher.submit(event)
    outbox.mark_delivery(fast.subscription_id, event.event_id, "dispatched")

    dispatcher.recover()

    assert dispatcher._workers[fast.subscription_id].queue.empty()
    assert [e.event_id for e in
            dispatcher._workers[slow.subscription_id].queue.get_nowait()] == [event.event_id]
    await dispatcher.stop()


@pytest.mark.asyncio
async def test_removing_a_subscription_drops_its_pending_deliveries(monkeypatch):
    _allow_hosts(monkeypatch, ["a.example.com"])

    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    dispatcher = WebhookDispatcher(store, outbox, client=client, debounce_window=0.01)
    dispatcher.add_subscription(sub)
    event = outbox.append(build_event(EventType.AGENT_REGISTERED,
                                      {"name": "a1", "organization": "org1"}, 0))
    dispatcher.submit(event)

    dispatcher.remove_subscription(sub.subscription_id)

    assert outbox.delivery_status(event.event_id, sub.subscription_id) is None
    assert outbox.list_pending() == []
    await dispatcher.stop()


# ---------- dispatcher fault tolerance (outbox/network are the boundary) ----------

class _ExplodingOutbox(MemoryOutbox):
    """MemoryOutbox whose selected boundary calls explode; the dispatcher must
    degrade to a log line instead of taking the broadcast plane down."""

    def __init__(self, **failing):
        super().__init__()
        self._failing = failing

    def _boom(self, name):
        if self._failing.get(name):
            raise OSError(f'{name} exploded')

    def ensure_deliveries(self, *args, **kwargs):
        self._boom('ensure_deliveries')
        return super().ensure_deliveries(*args, **kwargs)

    def drop_deliveries(self, *args, **kwargs):
        self._boom('drop_deliveries')
        return super().drop_deliveries(*args, **kwargs)

    def list_retryable_for(self, *args, **kwargs):
        self._boom('list_retryable_for')
        return super().list_retryable_for(*args, **kwargs)

    def retry_delivery(self, *args, **kwargs):
        self._boom('retry_delivery')
        return super().retry_delivery(*args, **kwargs)

    def mark_delivery(self, *args, **kwargs):
        self._boom('mark_delivery')
        return super().mark_delivery(*args, **kwargs)

    def list_pending(self, *args, **kwargs):
        self._boom('list_pending')
        return super().list_pending(*args, **kwargs)

    def cleanup(self, *args, **kwargs):
        self._boom('cleanup')
        return super().cleanup(*args, **kwargs)


class _CountingCleanupOutbox(MemoryOutbox):
    def __init__(self, removed=1):
        super().__init__()
        self.removed = removed
        self.cleanup_calls = 0

    def cleanup(self, *args, **kwargs):
        self.cleanup_calls += 1
        return self.removed


def _dispatcher(store, outbox, monkeypatch=None, handler=None, **kwargs):
    if monkeypatch is not None:
        _allow_hosts(monkeypatch, ['a.example.com'])
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler or (lambda r: httpx.Response(200))))
    params = dict(debounce_window=0.01, max_events_per_second=1000.0,
                  max_retries=0, backoff_base=0.01, backoff_max=0.02, client=client)
    params.update(kwargs)
    return WebhookDispatcher(store, outbox, **params)


def _seed_failed_delivery(outbox, sub_id):
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, [sub_id])
    outbox.mark_delivery(sub_id, event.event_id, "delivery_failed")
    return event


@pytest.mark.asyncio
async def test_dispatcher_stop_closes_a_client_it_owns():
    # no client injected: the dispatcher creates and must close its own
    dispatcher = WebhookDispatcher(MemorySubscriptionStore(), MemoryOutbox(),
                                   debounce_window=0.5, retry_interval=0.05)
    dispatcher.start()
    assert dispatcher._owns_client is True
    await asyncio.sleep(0.12)  # let the durable-retry sweep tick once

    await dispatcher.stop()

    assert dispatcher._client.is_closed


@pytest.mark.asyncio
async def test_submit_records_skipped_subscribers_without_filtering_them_out(monkeypatch):
    store = MemorySubscriptionStore()
    matching = store.create(Subscription("", "https://a.example.com/hook"))
    filtered = store.create(Subscription("", "https://a.example.com/hook",
                                         event_types=["AGENT_DELETED"]))
    outbox = MemoryOutbox()
    dispatcher = _dispatcher(store, outbox, monkeypatch)

    event = outbox.append(_event())
    dispatcher.submit(event)

    assert outbox.delivery_status(event.event_id, matching.subscription_id) == "pending"
    assert outbox.delivery_status(event.event_id, filtered.subscription_id) == "skipped"


@pytest.mark.asyncio
async def test_submit_with_untrackable_outbox_sends_nothing(monkeypatch):
    """If the delivery ledger cannot be written the event must stay untracked
    (never delivered behind the ledger's back)."""
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _ExplodingOutbox(ensure_deliveries=True)
    requests = []

    dispatcher = _dispatcher(store, outbox, monkeypatch,
                             handler=lambda r: requests.append(r.url) or httpx.Response(200))
    dispatcher.submit(_event())

    assert dispatcher._buffers == {}
    assert dispatcher._workers == {}
    assert requests == []


@pytest.mark.asyncio
async def test_submit_creates_a_worker_for_late_subscriptions(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    dispatcher = _dispatcher(store, outbox, monkeypatch)

    dispatcher.submit(outbox.append(_event()))

    assert sub.subscription_id in dispatcher._workers


@pytest.mark.asyncio
async def test_recover_without_subscribers_abandons_pending_events(monkeypatch):
    outbox = MemoryOutbox()
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, ["sub-gone"])
    dispatcher = _dispatcher(MemorySubscriptionStore(), outbox, monkeypatch)

    dispatcher.recover()

    assert outbox.list_after(0, 10)[0].status == "abandoned"


@pytest.mark.asyncio
async def test_recover_skips_subscriptions_without_a_worker(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, [sub.subscription_id])
    dispatcher = _dispatcher(store, outbox, monkeypatch)

    dispatcher.recover()  # workers not started: nothing is enqueued

    assert dispatcher._workers == {}
    assert outbox.list_pending_for(sub.subscription_id) != []  # stays durable


@pytest.mark.asyncio
async def test_recover_swallows_ledger_failures(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _ExplodingOutbox()
    event = outbox.append(_event())
    outbox.ensure_deliveries(event, [sub.subscription_id])  # seed a pending row
    outbox._failing = {'ensure_deliveries': True}  # re-fanning out now explodes
    dispatcher = _dispatcher(store, outbox, monkeypatch)

    dispatcher.recover()  # must not raise into the caller

    assert dispatcher._buffers == {}


@pytest.mark.asyncio
async def test_retry_loop_swallows_subscription_store_failures(monkeypatch):
    class _ExplodingStore(MemorySubscriptionStore):
        def __init__(self):
            super().__init__()
            self._list_calls = 0

        def list_all(self):
            self._list_calls += 1
            if self._list_calls > 3:  # start() consumes three; the sweep explodes
                raise OSError('store exploded')
            return super().list_all()

    store = _ExplodingStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    dispatcher = _dispatcher(store, MemoryOutbox(), debounce_window=0.5,
                             retry_interval=0.02)
    dispatcher.start()
    try:
        await asyncio.sleep(0.12)  # at least one durable-retry sweep ran
        assert store._list_calls >= 2  # the sweep survived the failure
    finally:
        await dispatcher.stop()


@pytest.mark.asyncio
async def test_retry_sweep_ignores_subscriptions_without_a_worker(monkeypatch):
    store = MemorySubscriptionStore()
    store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    _seed_failed_delivery(outbox, store.list_all()[0].subscription_id)
    dispatcher = _dispatcher(store, outbox, monkeypatch)

    assert dispatcher.retry_failed_deliveries() == 0


@pytest.mark.asyncio
async def test_retry_sweep_swallows_listing_failures(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _ExplodingOutbox(list_retryable_for=True)
    dispatcher = _dispatcher(store, outbox, monkeypatch)
    dispatcher.add_subscription(sub)

    assert dispatcher.retry_failed_deliveries() == 0


@pytest.mark.asyncio
async def test_retry_sweep_swallows_requeue_failures(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _ExplodingOutbox(retry_delivery=True)
    _seed_failed_delivery(outbox, sub.subscription_id)
    dispatcher = _dispatcher(store, outbox, monkeypatch)
    dispatcher.add_subscription(sub)

    assert dispatcher.retry_failed_deliveries() == 0


@pytest.mark.asyncio
async def test_retry_sweep_requeues_failed_deliveries_for_the_worker(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    event = _seed_failed_delivery(outbox, sub.subscription_id)
    dispatcher = _dispatcher(store, outbox, monkeypatch)
    dispatcher.add_subscription(sub)

    requeued = dispatcher.retry_failed_deliveries()

    assert requeued == 1
    batch = dispatcher._workers[sub.subscription_id].queue.get_nowait()
    assert [e.event_id for e in batch] == [event.event_id]


@pytest.mark.asyncio
async def test_remove_subscription_swallows_ledger_drop_failures(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _ExplodingOutbox(drop_deliveries=True)
    dispatcher = _dispatcher(store, outbox, monkeypatch)
    dispatcher.add_subscription(sub)

    dispatcher.remove_subscription(sub.subscription_id)  # must not raise

    assert sub.subscription_id not in dispatcher._workers


@pytest.mark.asyncio
async def test_subscription_management_from_a_foreign_loop_thread():
    """Subscriptions may be added/removed from another thread's event loop."""
    store = MemorySubscriptionStore()
    dispatcher = WebhookDispatcher(store, MemoryOutbox(), debounce_window=0.5,
                                   retry_interval=0.0)
    dispatcher.start()  # empty store: no workers yet
    try:
        def add_elsewhere():
            async def call():
                dispatcher.add_subscription(sub)
            asyncio.run(call())

        def remove_elsewhere():
            async def call():
                dispatcher.remove_subscription(sub.subscription_id)
            asyncio.run(call())

        sub = store.create(Subscription("", "https://a.example.com/hook"))
        thread = threading.Thread(target=add_elsewhere)
        thread.start()
        thread.join()
        await asyncio.sleep(0.05)
        assert sub.subscription_id in dispatcher._workers

        thread = threading.Thread(target=remove_elsewhere)
        thread.start()
        thread.join()
        await asyncio.sleep(0.05)
        assert sub.subscription_id not in dispatcher._workers
    finally:
        await dispatcher.stop()


@pytest.mark.asyncio
async def test_adding_the_same_subscription_twice_keeps_one_worker(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    dispatcher = _dispatcher(store, MemoryOutbox(), monkeypatch)

    dispatcher.add_subscription(sub)
    dispatcher.add_subscription(sub)

    assert list(dispatcher._workers) == [sub.subscription_id]


@pytest.mark.asyncio
async def test_flusher_swallows_recovery_and_cleanup_failures(monkeypatch):
    store = MemorySubscriptionStore()
    store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _ExplodingOutbox()
    dispatcher = _dispatcher(store, outbox, debounce_window=0.02, retry_interval=0.0)
    dispatcher.start()
    outbox._failing = {'list_pending': True, 'cleanup': True}  # recover/cleanup explode
    dispatcher._cleanup_counter = 3600  # force the periodic cleanup branch now
    try:
        await asyncio.sleep(0.15)
        assert dispatcher._cleanup_counter >= 1  # flusher loop survived
    finally:
        await dispatcher.stop()


@pytest.mark.asyncio
async def test_flusher_periodic_cleanup_records_removed_events(monkeypatch):
    store = MemorySubscriptionStore()
    store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _CountingCleanupOutbox(removed=2)
    dispatcher = _dispatcher(store, outbox, debounce_window=0.02, retry_interval=0.0)
    dispatcher.start()
    dispatcher._cleanup_counter = 3600
    try:
        await asyncio.sleep(0.15)
        assert outbox.cleanup_calls == 1
    finally:
        await dispatcher.stop()


@pytest.mark.asyncio
async def test_flush_buffers_drops_batches_for_vanished_workers(monkeypatch):
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    dispatcher = _dispatcher(store, MemoryOutbox(), monkeypatch)
    event = _event()
    dispatcher._buffers[(sub.subscription_id, event.event_id)] = event
    # direct defensive-path check: the worker was removed before the flush

    assert dispatcher._workers == {}
    dispatcher._flush_buffers()

    assert dispatcher._buffers == {}


@pytest.mark.asyncio
async def test_enqueue_without_a_worker_returns_zero(monkeypatch):
    dispatcher = _dispatcher(MemorySubscriptionStore(), MemoryOutbox(), monkeypatch)

    # direct defensive-path check: enqueue for an unknown subscription
    assert dispatcher._enqueue('sub_unknown', [_event()]) == 0


@pytest.mark.asyncio
async def test_deliver_batch_for_removed_subscription_is_a_no_op(monkeypatch):
    dispatcher = _dispatcher(MemorySubscriptionStore(), MemoryOutbox(), monkeypatch)

    # direct defensive-path check: subscription vanished before delivery
    await dispatcher._deliver_batch('sub_unknown', [_event()])


@pytest.mark.asyncio
async def test_rate_limited_batch_degrades_to_sync_required(monkeypatch):
    requests = []
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    dispatcher = _dispatcher(store, outbox, monkeypatch,
                             handler=lambda r: requests.append(str(r.url)) or httpx.Response(200))
    dispatcher.add_subscription(sub)
    event = outbox.append(_event())
    dispatcher.submit(event)
    dispatcher._buckets[sub.subscription_id].tokens = 0.0  # bucket fully drained

    dispatcher._flush_buffers()
    batch = dispatcher._workers[sub.subscription_id].queue.get_nowait()
    await dispatcher._process_batch(sub.subscription_id, batch)

    assert outbox.delivery_status(event.event_id, sub.subscription_id) == "degraded"
    # the raw events were NOT sent; only the SYNC_REQUIRED summary went out
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_transport_failure_marks_delivery_failed(monkeypatch):
    def handler(request):
        raise httpx.ConnectError('subscriber down', request=request)

    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    dispatcher = _dispatcher(store, outbox, monkeypatch, handler=handler,
                             max_retries=1, backoff_base=0.01, backoff_max=0.02)
    dispatcher.add_subscription(sub)
    event = outbox.append(_event())
    dispatcher.submit(event)

    dispatcher._flush_buffers()
    batch = dispatcher._workers[sub.subscription_id].queue.get_nowait()
    await dispatcher._process_batch(sub.subscription_id, batch)

    assert outbox.delivery_status(event.event_id, sub.subscription_id) == "delivery_failed"


@pytest.mark.asyncio
async def test_batch_failure_is_contained_in_the_worker(monkeypatch):
    """A ledger failure during marking must not kill the worker loop."""
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = _ExplodingOutbox(mark_delivery=True)
    dispatcher = _dispatcher(store, outbox, monkeypatch)
    dispatcher.add_subscription(sub)
    dispatcher.submit(outbox.append(_event()))

    dispatcher._flush_buffers()
    # let the real worker task consume the batch; the failure is logged there
    await asyncio.sleep(0.1)
    # the worker is still alive and idle again
    assert dispatcher._workers[sub.subscription_id].task.done() is False

    await dispatcher.stop()


@pytest.mark.asyncio
async def test_worker_queue_backpressure_keeps_unqueued_rows_durable(monkeypatch):
    """The per-worker queue holds one batch; overflow stays pending for the poll."""
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    dispatcher = _dispatcher(store, MemoryOutbox(), monkeypatch)
    dispatcher.add_subscription(sub)
    first, second = _event("a1"), _event("a2")

    assert dispatcher._enqueue(sub.subscription_id, [first]) == 1
    assert dispatcher._enqueue(sub.subscription_id, [second]) == 0  # queue full

    batch = dispatcher._workers[sub.subscription_id].queue.get_nowait()
    assert [e.event_id for e in batch] == [first.event_id]


@pytest.mark.asyncio
async def test_signed_subscription_sends_hmac_signature(monkeypatch):
    from agent_registry.broadcast.dispatcher import sign_payload

    captured = {}
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook", secret="hook-secret"))
    outbox = MemoryOutbox()

    def handler(request):
        captured['request'] = request
        return httpx.Response(200)

    dispatcher = _dispatcher(store, outbox, monkeypatch, handler=handler)
    dispatcher.add_subscription(sub)
    event = outbox.append(_event())
    dispatcher.submit(event)

    dispatcher._flush_buffers()
    batch = dispatcher._workers[sub.subscription_id].queue.get_nowait()
    await dispatcher._process_batch(sub.subscription_id, batch)

    request = captured['request']
    expected = sign_payload("hook-secret",
                            request.headers["X-Registry-Timestamp"], request.content)
    assert request.headers["X-Registry-Signature"] == expected


@pytest.mark.asyncio
async def test_unauthorized_destination_fails_closed(monkeypatch):
    """No allowlist configured: the policy check must stop all traffic."""
    requests = []
    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    dispatcher = _dispatcher(store, outbox,  # no _allow_hosts: allowlist is empty
                             handler=lambda r: requests.append(str(r.url)) or httpx.Response(200))
    dispatcher.add_subscription(sub)
    event = outbox.append(_event())
    dispatcher.submit(event)

    dispatcher._flush_buffers()
    batch = dispatcher._workers[sub.subscription_id].queue.get_nowait()
    await dispatcher._process_batch(sub.subscription_id, batch)

    assert outbox.delivery_status(event.event_id, sub.subscription_id) == "delivery_failed"
    assert requests == []  # nothing ever left the process


@pytest.mark.asyncio
async def test_malformed_destination_fails_fast_without_retries(monkeypatch):
    attempts = []

    def handler(request):
        attempts.append(str(request.url))
        raise httpx.InvalidURL('unparseable destination')

    store = MemorySubscriptionStore()
    sub = store.create(Subscription("", "https://a.example.com/hook"))
    outbox = MemoryOutbox()
    dispatcher = _dispatcher(store, outbox, monkeypatch, handler=handler,
                             max_retries=3, backoff_base=0.01, backoff_max=0.02)
    dispatcher.add_subscription(sub)
    event = outbox.append(_event())
    dispatcher.submit(event)

    dispatcher._flush_buffers()
    batch = dispatcher._workers[sub.subscription_id].queue.get_nowait()
    await dispatcher._process_batch(sub.subscription_id, batch)

    assert outbox.delivery_status(event.event_id, sub.subscription_id) == "delivery_failed"
    assert len(attempts) == 1  # InvalidURL must fail fast, not retry 4 times
