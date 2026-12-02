# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""scripts/run_ci_shards.py: chunking, retry policy and collection failures (#54).

subprocess.run is replaced by a scripted fake, so no pytest or coverage process
is started.
"""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'run_ci_shards.py'


@pytest.fixture
def shards():
    spec = importlib.util.spec_from_file_location('run_ci_shards_under_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeRun:
    """Answers the --co call with a listing and each shard call with a scripted code."""

    def __init__(self, listing, shard_codes, collect_code=0):
        self.listing, self.collect_code = listing, collect_code
        self.shard_codes = list(shard_codes)
        self.shard_calls = []

    def __call__(self, cmd, **kwargs):
        if '--co' in cmd:
            return SimpleNamespace(returncode=self.collect_code, stdout=self.listing,
                                   stderr='')
        self.shard_calls.append(cmd)
        return SimpleNamespace(returncode=self.shard_codes.pop(0))


def listing(*files_and_counts):
    lines = [f'{f}::test_{i}' for f, n in files_and_counts for i in range(n)]
    return '\n'.join(lines) + '\n'


def test_chunks_keep_whole_files_and_respect_the_size(shards):
    counts = {'tests/a.py': 30, 'tests/b.py': 30, 'tests/c.py': 30}
    assert shards.chunked(counts, 50) == [
        ['tests/a.py'], ['tests/b.py'], ['tests/c.py']]
    assert shards.chunked(counts, 60) == [['tests/a.py', 'tests/b.py'], ['tests/c.py']]
    # A single file larger than the size still gets its own chunk.
    assert shards.chunked({'tests/big.py': 80}, 50) == [['tests/big.py']]


def test_integration_pass_uses_smaller_chunks(shards):
    assert shards.CHUNK_SIZES['integration'] < shards.CHUNK_SIZE
    assert 'integration' in shards.PASSES


def test_shard_that_passes_on_retry_is_not_reported(shards, monkeypatch):
    fake = FakeRun(listing(('tests/a.py', 3)), shard_codes=[1, 0])
    monkeypatch.setattr(shards.subprocess, 'run', fake)
    assert shards.run_pass('integration') == []
    assert len(fake.shard_calls) == 2


def test_shard_that_fails_twice_is_reported_once(shards, monkeypatch):
    fake = FakeRun(listing(('tests/a.py', 3)), shard_codes=[1, 1])
    monkeypatch.setattr(shards.subprocess, 'run', fake)
    assert shards.run_pass('integration') == ['integration: 1']
    assert len(fake.shard_calls) == 2


def test_usage_error_is_reported_without_a_retry(shards, monkeypatch):
    fake = FakeRun(listing(('tests/a.py', 3)), shard_codes=[shards.USAGE_ERROR])
    monkeypatch.setattr(shards.subprocess, 'run', fake)
    assert shards.run_pass('integration') == ['integration: 1']
    assert len(fake.shard_calls) == 1


def test_collection_error_fails_the_pass_but_still_runs_what_was_collected(
        shards, monkeypatch, capsys):
    fake = FakeRun(listing(('tests/a.py', 3)), shard_codes=[0], collect_code=2)
    monkeypatch.setattr(shards.subprocess, 'run', fake)
    assert shards.run_pass('integration') == ['integration: collection']
    assert len(fake.shard_calls) == 1
    assert 'collection for -m "integration" exited 2' in capsys.readouterr().out


def test_each_shard_run_uses_the_pass_marker_expression(shards, monkeypatch):
    fake = FakeRun(listing(('tests/a.py', 3)), shard_codes=[0])
    monkeypatch.setattr(shards.subprocess, 'run', fake)
    shards.run_pass('not integration and not performance')
    cmd = fake.shard_calls[0]
    assert cmd[:6] == [sys.executable, '-m', 'coverage', 'run', '--append', '-m']
    assert cmd[cmd.index('-m', 6) + 1] == 'not integration and not performance'
    assert 'tests/a.py' in cmd
