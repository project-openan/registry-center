# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""The main app's lifespan replaces the startup/shutdown event handlers (#97).

Starlette 1.x removed add_event_handler and on_event. The hooks now run from one
lifespan, in the order the event handlers ran before, with the same failure
behaviour; start.py registers its hooks through add_startup_hook() and no
longer skips them silently when registration fails.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from agent_registry import server
import agent_registry.start  # noqa: F401  (registers the start.py startup hooks)

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def test_hooks_keep_the_order_of_the_former_event_handlers():
    assert [hook.__name__ for hook in server._STARTUP_HOOKS] == [
        '_initialize_registry_guarded',  # storage
        'startup_services',              # health, broadcast and token services
        'record_startup_log',            # start.py: startup audit record
        'start_watching',                # start.py: graph watcher
    ]
    assert [hook.__name__ for hook in server._SHUTDOWN_HOOKS] == [
        'close_registry', 'shutdown_services', 'shutdown_neo4j',
    ]


def _recorder(calls, name, fail=False, is_async=False):
    def record():
        calls.append(name)
        if fail:
            raise RuntimeError(name)

    async def record_async():
        record()

    record.__name__ = record_async.__name__ = name
    return record_async if is_async else record


async def _run_lifespan(calls):
    async with server.app.router.lifespan_context(server.app):
        calls.append('serving')


@pytest.mark.asyncio
async def test_lifespan_runs_sync_and_async_hooks_in_order(monkeypatch):
    calls = []
    monkeypatch.setattr(server, '_STARTUP_HOOKS', [
        _recorder(calls, 'sync start'), _recorder(calls, 'async start', is_async=True)])
    monkeypatch.setattr(server, '_SHUTDOWN_HOOKS', [
        _recorder(calls, 'sync stop'), _recorder(calls, 'async stop', is_async=True)])

    await _run_lifespan(calls)

    assert calls == ['sync start', 'async start', 'serving', 'sync stop', 'async stop']


@pytest.mark.asyncio
async def test_startup_failure_stops_later_hooks_and_skips_shutdown(monkeypatch):
    calls = []
    monkeypatch.setattr(server, '_STARTUP_HOOKS', [
        _recorder(calls, 'storage'), _recorder(calls, 'services', fail=True, is_async=True),
        _recorder(calls, 'audit')])
    monkeypatch.setattr(server, '_SHUTDOWN_HOOKS', [_recorder(calls, 'close')])

    with pytest.raises(RuntimeError, match='services'):
        await _run_lifespan(calls)

    assert calls == ['storage', 'services']


@pytest.mark.asyncio
async def test_shutdown_failure_stops_later_shutdown_hooks(monkeypatch):
    calls = []
    monkeypatch.setattr(server, '_STARTUP_HOOKS', [])
    monkeypatch.setattr(server, '_SHUTDOWN_HOOKS', [
        _recorder(calls, 'close registry', fail=True), _recorder(calls, 'services')])

    with pytest.raises(RuntimeError, match='close registry'):
        await _run_lifespan(calls)

    assert calls == ['serving', 'close registry']


def test_add_startup_hook_appends_after_the_existing_hooks(monkeypatch):
    monkeypatch.setattr(server, '_STARTUP_HOOKS', [server.startup_services])

    def later():
        pass

    server.add_startup_hook(later)

    assert server._STARTUP_HOOKS == [server.startup_services, later]


def test_start_does_not_skip_a_hook_that_fails_to_register():
    """start.py used to wrap registration in `except AttributeError: pass`, which
    dropped the audit record and the graph watcher without a word. Run in a
    child process so the half-imported module cannot leak into other tests."""
    code = (
        "import agent_registry.server as server\n"
        "def refuse(hook):\n"
        "    raise AttributeError('no hook registration')\n"
        "server.add_startup_hook = refuse\n"
        "import agent_registry.start\n"
    )
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True,
                            text=True, timeout=120)
    assert result.returncode != 0
    assert 'no hook registration' in result.stderr
