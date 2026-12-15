# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Fail on high or critical advisories in an installed Python environment (#97).

pip-audit lists the known advisories for every package installed in an
environment, but it cannot filter them by severity. This script runs pip-audit
against the environment of the interpreter given with --python, rates each
finding, and blocks high, critical and unreviewed unknown findings.

The rating comes from OSV (https://osv.dev), looked up for the finding's ID and
its aliases:

1. the GitHub-reviewed rating of a GHSA record (LOW, MODERATE, HIGH, CRITICAL),
   the same rating GitHub's own dependency checks use;
2. otherwise the CVSS v3 base score of a vector on any of those records;
3. otherwise the finding is rated unknown. Unknowns block by default. A
   time-limited review for the registry's Milvus client covers the four
   reviewed advisories up to a high rating; it is applied after rating and stays
   visible in warnings and the summary, and a critical rating, a listed fix or
   any other finding still blocks.

--ignore takes an advisory ID or any of its aliases and can be repeated. Ignored
findings and ignore entries that no longer match anything are reported, so the
list does not go stale unnoticed.

Run pip-audit from its own virtual environment so that its dependencies are not
audited as the service's:

    python -m venv /tmp/pip-audit
    /tmp/pip-audit/bin/python -m pip install "pip-audit>=2.10,<3"
    /tmp/pip-audit/bin/python scripts/dependency_audit.py --python "$(command -v python)"

Exit codes: 0 no blocking findings, 1 at least one blocking finding,
2 the audit itself failed (pip-audit or an OSV lookup did not succeed).
"""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

OSV_VULNS_URL = 'https://api.osv.dev/v1/vulns/'
OSV_TIMEOUT_SECONDS = 15
OSV_ATTEMPTS = 3

# Lowest to highest. Unrated findings are handled separately.
LEVELS = ('none', 'low', 'medium', 'high', 'critical')
FAIL_AT = 'high'

GHSA_RATINGS = {'LOW': 'low', 'MODERATE': 'medium', 'MEDIUM': 'medium',
                'HIGH': 'high', 'CRITICAL': 'critical'}

# CVSS v3.0/v3.1 base metric weights (FIRST CVSS v3.1 specification, section 7.4).
# PR has two weights: scope unchanged, scope changed.
CVSS3_WEIGHTS = {
    'AV': {'N': 0.85, 'A': 0.62, 'L': 0.55, 'P': 0.2},
    'AC': {'L': 0.77, 'H': 0.44},
    'PR': {'N': (0.85, 0.85), 'L': (0.62, 0.68), 'H': (0.27, 0.5)},
    'UI': {'N': 0.85, 'R': 0.62},
    'C': {'H': 0.56, 'L': 0.22, 'N': 0.0},
    'I': {'H': 0.56, 'L': 0.22, 'N': 0.0},
    'A': {'H': 0.56, 'L': 0.22, 'N': 0.0},
}
CVSS3_BASE_METRICS = ('AV', 'AC', 'PR', 'UI', 'S', 'C', 'I', 'A')


class AuditError(Exception):
    """The audit could not be completed, so its result cannot be trusted."""


@dataclass
class Finding:
    package: str
    version: str
    id: str
    aliases: list
    fix_versions: list
    severity: str = 'unknown'
    rated_by: str = ''

    @property
    def ids(self):
        return [self.id, *self.aliases]

    @property
    def fails(self):
        return self.severity == 'unknown' or LEVELS.index(self.severity) >= LEVELS.index(FAIL_AT)


@dataclass
class AuditResult:
    findings: list = field(default_factory=list)
    ignored: list = field(default_factory=list)
    deferred: list = field(default_factory=list)
    unused_ignores: list = field(default_factory=list)
    skipped: list = field(default_factory=list)

    @property
    def failing(self):
        return [f for f in self.findings if f.fails]


def _roundup(value):
    """CVSS v3.1 Roundup: the smallest one-decimal number >= value, float-safe.

    v3.0 rounded up without the float guard; over every possible base vector the
    two give the same score, so v3.0 vectors use this as well.
    """
    as_int = round(value * 100000)
    if as_int % 10000 == 0:
        return as_int / 100000.0
    return (math.floor(as_int / 10000) + 1) / 10.0


def cvss3_base_score(vector):
    """Base score of a CVSS v3.0/v3.1 vector, or None if it is not a valid one."""
    parts = vector.split('/')
    if parts[0] not in ('CVSS:3.0', 'CVSS:3.1'):
        return None
    metrics = {}
    for part in parts[1:]:
        name, sep, value = part.partition(':')
        if not sep or name in metrics:
            return None
        metrics[name] = value
    if any(m not in metrics for m in CVSS3_BASE_METRICS) or metrics['S'] not in ('U', 'C'):
        return None
    try:
        changed = metrics['S'] == 'C'
        av = CVSS3_WEIGHTS['AV'][metrics['AV']]
        ac = CVSS3_WEIGHTS['AC'][metrics['AC']]
        pr = CVSS3_WEIGHTS['PR'][metrics['PR']][1 if changed else 0]
        ui = CVSS3_WEIGHTS['UI'][metrics['UI']]
        c, i, a = (CVSS3_WEIGHTS[m][metrics[m]] for m in ('C', 'I', 'A'))
    except KeyError:
        return None

    iss = 1 - (1 - c) * (1 - i) * (1 - a)
    if changed:
        impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
    else:
        impact = 6.42 * iss
    if impact <= 0:
        return 0.0
    exploitability = 8.22 * av * ac * pr * ui
    if changed:
        return _roundup(min(1.08 * (impact + exploitability), 10))
    return _roundup(min(impact + exploitability, 10))


def level_for_score(score):
    """Qualitative rating of a CVSS v3 base score (specification, section 5)."""
    if score == 0:
        return 'none'
    if score < 4.0:
        return 'low'
    if score < 7.0:
        return 'medium'
    if score < 9.0:
        return 'high'
    return 'critical'


def fetch_osv(vuln_id, opener=urllib.request.urlopen, sleep=time.sleep):
    """The OSV record for *vuln_id*, or None if OSV does not know it.

    Retries network errors, rate limiting (HTTP 429) and server errors; a lookup
    that still fails, or fails with another HTTP error, raises AuditError,
    because a rating that could not be looked up is not a rating of 'none'.
    """
    url = OSV_VULNS_URL + urllib.parse.quote(vuln_id, safe='')
    last_error = None
    for attempt in range(OSV_ATTEMPTS):
        try:
            with opener(url, timeout=OSV_TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code != 429 and exc.code < 500:
                raise AuditError(f'OSV lookup of {vuln_id} failed: HTTP {exc.code}') from exc
            last_error = f'HTTP {exc.code}'
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = str(exc) or type(exc).__name__
        if attempt + 1 < OSV_ATTEMPTS:
            sleep(2 ** attempt)
    raise AuditError(f'OSV lookup of {vuln_id} failed after {OSV_ATTEMPTS} attempts: '
                     f'{last_error}')


def rate(finding, lookup):
    """Set finding.severity and finding.rated_by from the OSV records of its IDs.

    *lookup* maps an advisory ID to its OSV record (or None). The finding's own
    IDs are looked up first, then any alias those records add, so a PYSEC
    finding whose GHSA alias pip-audit did not report is still rated by GitHub.
    """
    records = {}
    pending = list(dict.fromkeys(finding.ids))
    for vuln_id in list(pending):
        record = lookup(vuln_id)
        records[vuln_id] = record
        for alias in (record or {}).get('aliases', []):
            if alias not in pending:
                pending.append(alias)
    for vuln_id in pending:
        if vuln_id not in records:
            records[vuln_id] = lookup(vuln_id)

    ratings = []
    for vuln_id, record in records.items():
        rating = ((record or {}).get('database_specific') or {}).get('severity')
        if isinstance(rating, str) and rating.upper() in GHSA_RATINGS:
            ratings.append((GHSA_RATINGS[rating.upper()], vuln_id))
    if ratings:
        level, source = max(ratings, key=lambda r: LEVELS.index(r[0]))
        finding.severity, finding.rated_by = level, f'{source} (GitHub-reviewed)'
        return finding

    scores = []
    for vuln_id, record in records.items():
        for entry in (record or {}).get('severity') or []:
            if entry.get('type') == 'CVSS_V3':
                score = cvss3_base_score(entry.get('score', ''))
                if score is not None:
                    scores.append((score, vuln_id))
    if scores:
        score, source = max(scores)
        finding.severity, finding.rated_by = level_for_score(score), f'{source} (CVSS {score})'
        return finding

    finding.severity, finding.rated_by = 'unknown', 'no GitHub rating or CVSS v3 vector'
    return finding


def run_pip_audit(python, runner=subprocess.run):
    """Run pip-audit against *python*'s environment; return findings, skipped packages and versions."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / 'pip-audit.json'
        cmd = [sys.executable, '-m', 'pip_audit', '--format', 'json', '--output', str(report),
               '--progress-spinner', 'off', '--desc', 'off', '--aliases', 'on']
        env = {**os.environ, 'PIPAPI_PYTHON_LOCATION': python}
        completed = runner(cmd, env=env, capture_output=True, text=True)
        # pip-audit exits 1 when it finds advisories, and also on its own errors;
        # only a report written by this run tells the two apart.
        if completed.returncode not in (0, 1) or not report.is_file():
            detail = (completed.stderr or completed.stdout or '').strip()
            raise AuditError(f'pip-audit failed (exit {completed.returncode}): {detail}')
        try:
            data = json.loads(report.read_text(encoding='utf-8'))
        except ValueError as exc:
            raise AuditError(f'pip-audit wrote an unreadable report: {exc}') from exc

    findings, skipped, seen = [], [], set()
    versions = {}
    for dep in data.get('dependencies', []):
        if 'skip_reason' in dep:
            skipped.append((dep.get('name', '?'), dep['skip_reason']))
            continue
        package = dep['name'].lower()
        versions[package] = dep['version']
        for vuln in dep.get('vulns', []):
            key = (package, dep['version'], vuln['id'])
            if key in seen:
                continue
            seen.add(key)
            findings.append(Finding(dep['name'], dep['version'], vuln['id'],
                                    list(vuln.get('aliases') or []),
                                    list(vuln.get('fix_versions') or [])))
    return findings, skipped, versions


# Reviewed 2026-12-14 for the registry-managed Milvus schema only, and
# re-reviewed 2026-12-15 after OSV rated PYSEC-2026-4404 HIGH (CVSS 8.4) and
# PYSEC-2026-4405 MEDIUM (CVSS 6.8). AgentCard is VARCHAR, embeddings are
# FLOAT_VECTOR, and dynamic JSON has fixed scalar metadata keys. This path
# decodes protobuf bytes, not released memoryviews. The rating does not change
# what this path hands to orjson, so the reviewed findings stay deferred while a
# critical rating, a listed fix, another advisory or the expiry date still
# blocks. See test_nested_card_stays_out_of_dynamic_milvus_metadata. Recheck on
# expiry.
MILVUS_REVIEW_END = date(2026, 12, 28)
MILVUS_ADVISORIES = frozenset({
    'PYSEC-2026-4403',  # JSON key substitution
    'PYSEC-2026-4404',  # mixed string and number arrays
    'PYSEC-2026-4405',  # released memoryview
    'PYSEC-2026-4406',  # nested arrays
})


def utc_today():
    return datetime.now(timezone.utc).date()


def deferred_for_milvus(finding, versions, record):
    """Keep the review narrower than an unconditional --ignore."""
    return (
        finding.package.lower() == 'orjson' and finding.version == '3.13.0'
        and versions.get('pymilvus') == '2.6.18'
        and finding.id in MILVUS_ADVISORIES
        and record is not None and record.get('id') == finding.id
        and finding.severity != 'critical' and not finding.fix_versions
        and date(2026, 12, 14) <= utc_today() < MILVUS_REVIEW_END
    )


def audit(python, ignores, runner=subprocess.run, lookup=fetch_osv):
    findings, skipped, versions = run_pip_audit(python, runner)
    result = AuditResult(skipped=skipped)
    used = set()
    cache = {}

    def cached(vuln_id):
        if vuln_id not in cache:
            cache[vuln_id] = lookup(vuln_id)
        return cache[vuln_id]

    for finding in findings:
        matched = [i for i in finding.ids if i in ignores]
        if matched:
            used.update(matched)
            result.ignored.append(finding)
            continue
        rate(finding, cached)
        if deferred_for_milvus(finding, versions, cached(finding.id)):
            result.deferred.append(finding)
        else:
            result.findings.append(finding)
    result.unused_ignores = sorted(set(ignores) - used)
    order = {level: n for n, level in enumerate(('unknown',) + LEVELS[::-1])}
    result.findings.sort(key=lambda f: (order[f.severity], f.package.lower(), f.id))
    return result


def _escape(text):
    """Escape a GitHub Actions workflow-command message."""
    return text.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def describe(finding):
    aliases = f" ({', '.join(finding.aliases)})" if finding.aliases else ''
    fix = ', '.join(finding.fix_versions) or 'none listed'
    return (f'{finding.severity.upper()}: {finding.package} {finding.version} '
            f'{finding.id}{aliases}, fixed in {fix} [{finding.rated_by}]')


def report(result, out=sys.stdout, annotate=False, summary_path=None):
    def emit(kind, text):
        if annotate:
            print(f'::{kind}::{_escape(text)}', file=out)
        else:
            print(f'{kind}: {text}', file=out)

    for finding in result.findings:
        emit('error' if finding.fails else 'warning', describe(finding))
    for finding in result.deferred:
        emit('warning', f'{describe(finding)} - deferred until {MILVUS_REVIEW_END} UTC')
    for finding in result.ignored:
        print(f'ignored: {finding.package} {finding.version}: {finding.id}', file=out)
    for entry in result.unused_ignores:
        emit('warning', f'--ignore {entry} no longer matches any finding; remove it')
    for name, reason in result.skipped:
        emit('warning', f'{name} was not audited: {reason}')

    failing = result.failing
    if failing:
        verdict = (f'{len(failing)} finding(s) rated {FAIL_AT} or above, or unrated; '
                   f'{len(result.findings) - len(failing)} below {FAIL_AT}')
    else:
        verdict = f'no finding rated {FAIL_AT} or above ({len(result.findings)} below {FAIL_AT})'
    if result.deferred:
        verdict += f', {len(result.deferred)} deferred until {MILVUS_REVIEW_END} UTC'
    print(f'Dependency audit: {verdict}, {len(result.ignored)} ignored.', file=out)

    if summary_path:
        lines = ['## Dependency audit', '', verdict + f', {len(result.ignored)} ignored.', '']
        if result.deferred:
            lines += [f'- Deferred: {describe(f)}' for f in result.deferred] + ['']
        if result.findings:
            lines += ['| Severity | Package | Advisory | Fixed in | Rated by |',
                      '|---|---|---|---|---|']
            lines += [f'| {f.severity} | {f.package} {f.version} | {f.id} | '
                      f"{', '.join(f.fix_versions) or '-'} | {f.rated_by} |"
                      for f in result.findings]
        with open(summary_path, 'a', encoding='utf-8') as handle:
            handle.write('\n'.join(lines) + '\n')


def main(argv=None, runner=subprocess.run, lookup=fetch_osv, out=sys.stdout):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--python', required=True,
                        help='interpreter whose installed packages are audited')
    parser.add_argument('--ignore', action='append', default=[], metavar='ID',
                        help='accepted advisory ID or alias; repeat for each one')
    args = parser.parse_args(argv)

    try:
        result = audit(args.python, set(args.ignore), runner=runner, lookup=lookup)
    except AuditError as exc:
        print(f'Dependency audit could not be completed: {exc}', file=out)
        return 2
    report(result, out=out, annotate=os.environ.get('GITHUB_ACTIONS') == 'true',
           summary_path=os.environ.get('GITHUB_STEP_SUMMARY'))
    return 1 if result.failing else 0


if __name__ == '__main__':
    sys.exit(main())
