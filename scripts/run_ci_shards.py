# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Run the backend test suite in whole-file chunks with a merged coverage gate.

A single pytest process over the full suite dies silently mid-run on both the
corporate windows image and the github-hosted ubuntu runner (exit code 1, no
traceback, no FAILED lines) once enough child processes have been spawned.
Whole-file chunks keep every intra-file fixture in one process while keeping
each pytest process below the instability threshold; coverage data is appended
across chunks and gated at 85% at the end (statement coverage, per
.coveragerc).

Tests run in two passes into the same coverage data (#54, tests/TEST_DESIGN.md
section 0): unit tests, then integration tests. The gate covers both; tests
marked performance are left to the performance workflow. ``-m EXPR`` replaces
the passes with a single selection, e.g. for a local run.
"""

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CHUNK_SIZE = 500
PASSES = ('not integration and not performance', 'integration')
# Integration tests spawn servers, CLI subprocesses and real database connections,
# the load that triggers the silent crash, so they run in smaller chunks.
CHUNK_SIZES = {'integration': 50}
USAGE_ERROR = 4  # pytest exit code for a usage error, e.g. a misclassified test


def collect(markexpr: str) -> tuple:
    """Collect per-file test counts for one marker selection.

    Imports every test module once. Returns ``(counts, ok)``; ``ok`` is False
    when collection reported errors, e.g. a test module that cannot be imported.
    """
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', 'tests/', '--co', '-q', '-m', markexpr],
        cwd=str(REPO), capture_output=True, text=True)
    ok = proc.returncode in (0, 5)  # 5: nothing selected
    if not ok:
        # Run what could be collected, but fail the job at the end: a module
        # that does not import must not silently shrink the suite.
        tail = '\n'.join((proc.stdout + proc.stderr).splitlines()[-40:])
        print(f'collection for -m "{markexpr}" exited {proc.returncode}:\n{tail}',
              flush=True)
    counts = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if '::' in line and line.startswith('tests/'):
            f = line.split('::')[0].replace('\\', '/')
            counts[f] = counts.get(f, 0) + 1
    return counts, ok


def chunked(counts: dict, size: int = CHUNK_SIZE) -> list:
    ordered = sorted(counts)  # tests/cli/ sorts before tests/test_*.py
    chunks, cur, n = [], [], 0
    for f in ordered:
        c = counts[f]
        if cur and n + c > size:
            chunks.append(cur)
            cur, n = [], 0
        cur.append(f)
        n += c
    if n:
        chunks.append(cur)
    return chunks


def run_pass(markexpr: str) -> list:
    """Run one marker selection in chunks, appending coverage.

    Returns the shards that kept failing after the retry.
    """
    counts, collected_ok = collect(markexpr)
    chunks = chunked(counts, CHUNK_SIZES.get(markexpr, CHUNK_SIZE))
    print(f'--- pass -m "{markexpr}": collected {sum(counts.values())} tests '
          f'in {len(counts)} files; split into {len(chunks)} chunks', flush=True)

    failed_shards = [] if collected_ok else [f'{markexpr}: collection']
    for i, chunk in enumerate(chunks, 1):
        total = sum(counts[f] for f in chunk)
        print(f'=== shard {i}/{len(chunks)}: {total} tests in {len(chunk)} files ===',
              flush=True)
        # 崩溃类退出（无 FAILED 行的静默 exit 1）自动重试一次；真实用例失败
        # 重试后仍是失败，结果不变
        for attempt in (1, 2):
            r = subprocess.run(
                [sys.executable, '-m', 'coverage', 'run', '--append', '-m', 'pytest',
                 *chunk, '-m', markexpr, '-q', '--tb=short'],
                cwd=str(REPO))
            if r.returncode in (0, 5):
                break
            if r.returncode == USAGE_ERROR:
                # Deterministic (e.g. a misclassified test): a retry cannot help.
                print(f'shard {i} exited {r.returncode} (usage error); not retried',
                      flush=True)
                failed_shards.append(f'{markexpr}: {i}')
                break
            if attempt == 1:
                print(f'shard {i} exited {r.returncode}; retrying once', flush=True)
            else:
                failed_shards.append(f'{markexpr}: {i}')
    return failed_shards


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument(
        '-m', dest='markexpr', default=None,
        help='run a single marker selection instead of the default passes')
    args = parser.parse_args()

    failed_shards = []
    for markexpr in ([args.markexpr] if args.markexpr else PASSES):
        failed_shards += run_pass(markexpr)

    gate = subprocess.run(
        [sys.executable, '-m', 'coverage', 'report', '--fail-under=85'],
        cwd=str(REPO))
    subprocess.run([sys.executable, '-m', 'coverage', 'xml'], cwd=str(REPO))

    if failed_shards:
        print(f'failed (collection, or shards still failing after retry): '
              f'{failed_shards}', flush=True)
        return 1
    return gate.returncode


if __name__ == '__main__':
    sys.exit(main())
