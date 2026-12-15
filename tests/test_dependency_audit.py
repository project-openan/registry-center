# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""scripts/dependency_audit.py and the dependency-audit workflow (#97).

The gate fails CI on high or critical advisories, so these tests pin the parts
that decide a verdict: the CVSS v3 base score, the order in which a rating is
chosen, unrated advisories failing, the ignore list, and a failed lookup never
passing as "nothing found". pip-audit and OSV are replaced by fakes, so no
process is started and nothing goes over the network.
"""

import importlib.util
import io
import json
import sys
import urllib.error
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / 'scripts' / 'dependency_audit.py'
WORKFLOW = REPO / '.github' / 'workflows' / 'dependency-audit.yml'


@pytest.fixture
def audit():
    spec = importlib.util.spec_from_file_location('dependency_audit_under_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ghsa(rating, *aliases):
    return {'aliases': list(aliases), 'database_specific': {'severity': rating}}


def cvss(vector, *aliases):
    return {'aliases': list(aliases), 'severity': [{'type': 'CVSS_V3', 'score': vector}]}


CRITICAL_VECTOR = 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H'   # 9.8
MEDIUM_VECTOR = 'CVSS:3.1/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N'     # 5.5
# Ratings OSV published on 2026-12-15 for the two reviewed orjson advisories.
ORJSON_HIGH_VECTOR = 'CVSS:3.1/AV:L/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H'     # 8.4, PYSEC-2026-4404
ORJSON_MEDIUM_VECTOR = 'CVSS:3.1/AV:L/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:H'   # 6.8, PYSEC-2026-4405


class FakePipAudit:
    """Stands in for subprocess.run: writes a pip-audit JSON report, records the call."""

    def __init__(self, dependencies, returncode=None, write=True, stderr=''):
        self.dependencies, self.write, self.stderr = dependencies, write, stderr
        self.returncode = returncode
        self.calls = []

    def __call__(self, cmd, env=None, **kwargs):
        self.calls.append((cmd, env))
        if self.write:
            output = Path(cmd[cmd.index('--output') + 1])
            output.write_text(json.dumps({'dependencies': self.dependencies, 'fixes': []}),
                              encoding='utf-8')
        has_vulns = any(d.get('vulns') for d in self.dependencies)
        code = self.returncode if self.returncode is not None else int(has_vulns)
        return SimpleNamespace(returncode=code, stdout='', stderr=self.stderr)


def dep(name, version, *vulns):
    return {'name': name, 'version': version,
            'vulns': [{'id': v[0], 'aliases': list(v[1]), 'fix_versions': list(v[2])}
                      for v in vulns]}


class Lookup:
    def __init__(self, records):
        self.records, self.calls = records, []

    def __call__(self, vuln_id):
        self.calls.append(vuln_id)
        return self.records.get(vuln_id)


# --- CVSS v3 base score -----------------------------------------------------------

@pytest.mark.parametrize('vector, score', [
    (CRITICAL_VECTOR, 9.8),
    ('CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H', 10.0),   # scope changed, capped at 10
    (MEDIUM_VECTOR, 5.5),
    (ORJSON_HIGH_VECTOR, 8.4),
    (ORJSON_MEDIUM_VECTOR, 6.8),
    ('CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N', 6.1),    # scope changed lifts PR/impact
    ('CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:C/C:L/I:N/A:N', 5.0),    # PR:L weight under S:C
    ('CVSS:3.1/AV:P/AC:H/PR:H/UI:R/S:U/C:L/I:N/A:N', 1.6),
    ('CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N', 0.0),    # no impact scores 0
    ('CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H', 9.8),    # v3.0 vectors are scored too
    (CRITICAL_VECTOR + '/E:U/RL:O/RC:R/CR:L', 9.8),           # only base metrics count
])
def test_cvss3_base_score_matches_the_specification(audit, vector, score):
    """Reference scores from the FIRST CVSS v3.1 calculator; the script was also
    checked against the cvss library on all 5184 base vectors of each version."""
    assert audit.cvss3_base_score(vector) == score


@pytest.mark.parametrize('vector', [
    '',
    'CVSS:2.0/AV:N/AC:L/Au:N/C:P/I:P/A:P',                      # other version
    'CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N',
    'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H',                  # missing a base metric
    'CVSS:3.1/AV:X/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H',              # unknown value
    'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:X/C:H/I:H/A:H',              # unknown scope
    'CVSS:3.1/AV:N/AV:L/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H',         # metric given twice
    'CVSS:3.1/AVN/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H',               # not name:value
])
def test_cvss3_base_score_rejects_what_it_cannot_score(audit, vector):
    assert audit.cvss3_base_score(vector) is None


@pytest.mark.parametrize('score, level', [
    (0.0, 'none'), (0.1, 'low'), (3.9, 'low'), (4.0, 'medium'), (6.9, 'medium'),
    (7.0, 'high'), (8.9, 'high'), (9.0, 'critical'), (10.0, 'critical'),
])
def test_score_boundaries_follow_the_cvss_ratings(audit, score, level):
    assert audit.level_for_score(score) == level


# --- rating a finding ---------------------------------------------------------------

def finding(audit, vuln_id='PYSEC-1', aliases=()):
    return audit.Finding('pkg', '1.0', vuln_id, list(aliases), ['2.0'])


def test_github_rating_wins_over_a_cvss_score(audit):
    lookup = Lookup({'PYSEC-1': cvss(CRITICAL_VECTOR), 'GHSA-a': ghsa('MODERATE')})
    rated = audit.rate(finding(audit, aliases=['GHSA-a']), lookup)
    assert (rated.severity, rated.rated_by) == ('medium', 'GHSA-a (GitHub-reviewed)')
    assert not rated.fails


def test_the_highest_github_rating_is_used(audit):
    # The records name each other as aliases, as OSV records do; each is looked up once.
    lookup = Lookup({'GHSA-a': ghsa('LOW', 'GHSA-b'), 'GHSA-b': ghsa('CRITICAL', 'GHSA-a')})
    rated = audit.rate(finding(audit, 'GHSA-a', ['GHSA-b']), lookup)
    assert (rated.severity, rated.rated_by) == ('critical', 'GHSA-b (GitHub-reviewed)')
    assert rated.fails
    assert lookup.calls == ['GHSA-a', 'GHSA-b']


def test_a_ghsa_alias_found_only_in_the_osv_record_is_used(audit):
    """pip-audit reported no GHSA alias; the PYSEC record names one."""
    lookup = Lookup({'PYSEC-1': cvss(MEDIUM_VECTOR, 'GHSA-x'), 'GHSA-x': ghsa('HIGH')})
    rated = audit.rate(finding(audit), lookup)
    assert (rated.severity, rated.rated_by) == ('high', 'GHSA-x (GitHub-reviewed)')
    assert lookup.calls == ['PYSEC-1', 'GHSA-x']


def test_without_a_github_rating_the_highest_cvss_score_rates_it(audit):
    lookup = Lookup({'PYSEC-1': cvss(MEDIUM_VECTOR), 'CVE-1': cvss(CRITICAL_VECTOR),
                     'GHSA-n': {'aliases': [], 'database_specific': {'severity': 'UNKNOWN'}}})
    rated = audit.rate(finding(audit, aliases=['CVE-1', 'GHSA-n']), lookup)
    assert (rated.severity, rated.rated_by) == ('critical', 'CVE-1 (CVSS 9.8)')


def test_an_advisory_with_no_usable_rating_is_unknown_and_fails(audit):
    lookup = Lookup({'PYSEC-1': {'aliases': [], 'severity': [
        {'type': 'CVSS_V4', 'score': 'CVSS:4.0/AV:N'},
        {'type': 'CVSS_V3', 'score': 'not a vector'}]}})
    rated = audit.rate(finding(audit, aliases=['CVE-404']), lookup)
    assert rated.severity == 'unknown'
    assert rated.fails


# --- OSV lookup ----------------------------------------------------------------------

class FakeOpener:
    """Plays a scripted sequence of OSV responses: a dict is a 200 body, an int an
    HTTP error, an exception is raised as is."""

    def __init__(self, *responses):
        self.responses, self.urls = list(responses), []

    def __call__(self, url, timeout):
        self.urls.append(url)
        response = self.responses.pop(0)
        if isinstance(response, int):
            raise urllib.error.HTTPError(url, response, 'error', {}, io.BytesIO(b'{}'))
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(json.dumps(response).encode())


def test_osv_record_is_returned_and_the_id_is_quoted(audit):
    opener = FakeOpener({'id': 'GHSA-a'})
    assert audit.fetch_osv('GHSA a/b', opener=opener) == {'id': 'GHSA-a'}
    assert opener.urls == ['https://api.osv.dev/v1/vulns/GHSA%20a%2Fb']


def test_an_id_osv_does_not_know_is_none(audit):
    assert audit.fetch_osv('CVE-1', opener=FakeOpener(404)) is None


def test_server_errors_rate_limits_and_network_errors_are_retried(audit):
    sleeps = []
    opener = FakeOpener(503, 429, {'id': 'X'})
    assert audit.fetch_osv('X', opener=opener, sleep=sleeps.append) == {'id': 'X'}
    assert sleeps == [1, 2]

    opener = FakeOpener(urllib.error.URLError('down'), TimeoutError(), {'id': 'Y'})
    assert audit.fetch_osv('Y', opener=opener, sleep=lambda s: None) == {'id': 'Y'}


def test_a_lookup_that_keeps_failing_fails_the_audit(audit):
    sleeps = []
    opener = FakeOpener(500, urllib.error.URLError('down'), 502)
    with pytest.raises(audit.AuditError, match='after 3 attempts: HTTP 502'):
        audit.fetch_osv('X', opener=opener, sleep=sleeps.append)
    assert sleeps == [1, 2]


def test_a_client_error_fails_at_once(audit):
    opener = FakeOpener(403, {'id': 'never reached'})
    with pytest.raises(audit.AuditError, match='HTTP 403'):
        audit.fetch_osv('X', opener=opener, sleep=pytest.fail)
    assert len(opener.urls) == 1


def test_an_unreadable_osv_body_is_retried_like_a_network_error(audit):
    class Broken(FakeOpener):
        def __call__(self, url, timeout):
            self.urls.append(url)
            return io.BytesIO(b'<html>')

    with pytest.raises(audit.AuditError, match='after 3 attempts'):
        audit.fetch_osv('X', opener=Broken(), sleep=lambda s: None)


# --- running pip-audit -------------------------------------------------------------

def test_pip_audit_audits_the_given_interpreter_from_its_own_environment(audit):
    runner = FakePipAudit([dep('requests', '2.32.5', ('PYSEC-1', ['GHSA-a'], ['2.33.0']))])
    findings, skipped, versions = audit.run_pip_audit('/target/python', runner)
    assert versions == {'requests': '2.32.5'}
    cmd, env = runner.calls[0]
    assert cmd[:3] == [sys.executable, '-m', 'pip_audit']
    assert env['PIPAPI_PYTHON_LOCATION'] == '/target/python'
    assert [(f.package, f.version, f.id, f.aliases, f.fix_versions) for f in findings] == [
        ('requests', '2.32.5', 'PYSEC-1', ['GHSA-a'], ['2.33.0'])]
    assert skipped == []


def test_duplicate_findings_are_reported_once_and_skipped_packages_are_kept(audit):
    vuln = ('PYSEC-1', [], [])
    runner = FakePipAudit([dep('PyJWT', '2.10.1', vuln, vuln), dep('pyjwt', '2.10.1', vuln),
                           {'name': 'local-pkg', 'skip_reason': 'not on PyPI'}])
    findings, skipped, versions = audit.run_pip_audit('python', runner)
    assert versions == {'pyjwt': '2.10.1'}
    assert [f.id for f in findings] == ['PYSEC-1']
    assert skipped == [('local-pkg', 'not on PyPI')]


@pytest.mark.parametrize('runner, message', [
    (FakePipAudit([], returncode=2, write=False, stderr='boom'), 'exit 2'),
    (FakePipAudit([], returncode=1, write=False, stderr='no network'), 'no network'),
    (FakePipAudit([], returncode=2, stderr='bad'), 'exit 2'),
])
def test_a_failed_pip_audit_run_fails_the_audit(audit, runner, message):
    """Exit 1 is also pip-audit's error code: without a report it is not a result."""
    with pytest.raises(audit.AuditError, match=message):
        audit.run_pip_audit('python', runner)


def test_an_unreadable_report_fails_the_audit(audit):
    def runner(cmd, env=None, **kwargs):
        Path(cmd[cmd.index('--output') + 1]).write_text('{', encoding='utf-8')
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    with pytest.raises(audit.AuditError, match='unreadable report'):
        audit.run_pip_audit('python', runner)


# --- the whole audit ------------------------------------------------------------------

REPORT = [
    dep('cryptography', '46.0.7', ('PYSEC-c', ['GHSA-c'], ['50.0.0'])),
    dep('requests', '2.32.5', ('PYSEC-r', ['GHSA-r'], ['2.33.0'])),
    dep('pyjwt', '2.10.1', ('PYSEC-j', ['GHSA-j'], ['2.12.0']), ('PYSEC-u', [], [])),
]
RECORDS = {'GHSA-c': ghsa('CRITICAL'), 'GHSA-r': ghsa('MODERATE'), 'GHSA-j': ghsa('HIGH')}


def run_main(audit, argv, report=REPORT, records=RECORDS):
    out = io.StringIO()
    code = audit.main(['--python', 'python', *argv], runner=FakePipAudit(report),
                      lookup=Lookup(records), out=out)
    return code, out.getvalue()


def test_high_critical_and_unrated_findings_fail_and_lower_ones_only_warn(audit, monkeypatch):
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    code, out = run_main(audit, [])
    assert code == 1
    lines = out.splitlines()
    # Worst first: unknown, critical, high, then the medium warning.
    assert [line.split(':')[1].strip() for line in lines[:4]] == [
        'UNKNOWN', 'CRITICAL', 'HIGH', 'MEDIUM']
    assert lines[0].startswith('error: UNKNOWN: pyjwt 2.10.1 PYSEC-u')
    assert lines[3].startswith('warning: MEDIUM: requests 2.32.5 PYSEC-r (GHSA-r)')
    assert lines[-1] == ('Dependency audit: 3 finding(s) rated high or above, or unrated; '
                         '1 below high, 0 ignored.')


def test_medium_and_low_findings_alone_pass(audit, monkeypatch):
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    code, out = run_main(audit, [], report=REPORT[1:2])
    assert code == 0
    assert out.splitlines()[-1] == ('Dependency audit: no finding rated high or above '
                                    '(1 below high), 0 ignored.')


def test_ignore_matches_an_id_or_an_alias_and_reports_stale_entries(audit, monkeypatch):
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    lookup = Lookup(RECORDS)
    out = io.StringIO()
    code = audit.main(['--python', 'python', '--ignore', 'GHSA-c', '--ignore', 'PYSEC-j',
                       '--ignore', 'PYSEC-u', '--ignore', 'GHSA-gone'],
                      runner=FakePipAudit(REPORT), lookup=lookup, out=out)
    assert code == 0
    assert 'ignored: cryptography 46.0.7: PYSEC-c' in out.getvalue()
    assert 'warning: --ignore GHSA-gone no longer matches any finding; remove it' in out.getvalue()
    # Ignored findings are not looked up at all.
    assert set(lookup.calls) == {'PYSEC-r', 'GHSA-r'}


ORJSON_IDS = ('PYSEC-2026-4403', 'PYSEC-2026-4404', 'PYSEC-2026-4405', 'PYSEC-2026-4406')


def milvus_report(advisory=ORJSON_IDS[0], *, package='orjson', version='3.13.0',
                  client='2.6.18', fixes=()):
    return [dep('pymilvus', client), dep(package, version, (advisory, [], fixes))]


@pytest.fixture
def review_window(audit, monkeypatch):
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    monkeypatch.setattr(audit, 'utc_today', lambda: date(2026, 12, 14))
    return {key: {'id': key} for key in ORJSON_IDS}


def test_reviewed_findings_remain_visible_in_annotations_and_summary(
        audit, review_window, monkeypatch, tmp_path):
    summary = tmp_path / 'summary.md'
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(summary))
    report = [dep('pymilvus', '2.6.18'), dep('orjson', '3.13.0', *[(key, [], []) for key in ORJSON_IDS])]
    code, out = run_main(audit, [], report, review_window)
    assert code == 0
    assert out.count('::warning::') == 4
    text = summary.read_text(encoding='utf-8')
    for key in ORJSON_IDS:
        assert key in out and key in text
    assert '2026-12-28' in out and '2026-12-28' in text
    assert '4 deferred' in text and '0 ignored' in text


@pytest.mark.parametrize('change', [
    {'package': 'other'}, {'version': '3.13.1'}, {'client': '2.6.19'},
    {'advisory': 'PYSEC-2026-9999'}, {'fixes': ['3.13.1']},
])
def test_review_does_not_cover_a_different_finding_or_available_fix(audit, review_window, change):
    report = milvus_report(**change)
    key = report[-1]['vulns'][0]['id']
    assert run_main(audit, [], report, {key: {'id': key}})[0] == 1


def test_review_needs_the_client_and_an_existing_advisory(audit, review_window):
    assert run_main(audit, [], milvus_report()[1:], review_window)[0] == 1
    assert run_main(audit, [], milvus_report(), {})[0] == 1


@pytest.mark.parametrize('level, expected', [('HIGH', 0), ('CRITICAL', 1)])
def test_review_covers_a_reviewed_rating_but_still_blocks_critical(
        audit, review_window, level, expected):
    key = ORJSON_IDS[0]
    review_window[key]['aliases'] = ['GHSA-rated']
    review_window['GHSA-rated'] = ghsa(level)
    code, out = run_main(audit, [], milvus_report(), review_window)
    assert code == expected and level in out
    assert ('deferred' in out) is (expected == 0)


@pytest.mark.parametrize('day', [date(2026, 12, 13), date(2026, 12, 28)])
def test_review_blocks_outside_the_utc_window(audit, review_window, monkeypatch, day):
    monkeypatch.setattr(audit, 'utc_today', lambda: day)
    assert run_main(audit, [], milvus_report(), review_window)[0] == 1


def test_review_covers_the_ratings_published_for_4404_and_4405(audit, review_window):
    """OSV rated two of the reviewed advisories on 2026-12-15: 4404 HIGH (8.4), 4405 MEDIUM (6.8).

    The exposure reviewed on 2026-12-14 does not depend on the score, so both stay
    deferred; a critical rating still blocks.
    """
    review_window[ORJSON_IDS[1]].update(cvss(ORJSON_HIGH_VECTOR))
    review_window[ORJSON_IDS[2]].update(cvss(ORJSON_MEDIUM_VECTOR))
    report = [dep('pymilvus', '2.6.18'),
              dep('orjson', '3.13.0', (ORJSON_IDS[1], [], []), (ORJSON_IDS[2], [], []))]
    code, out = run_main(audit, [], report, review_window)
    assert code == 0
    assert 'HIGH' in out and 'MEDIUM' in out and '2 deferred' in out

    review_window[ORJSON_IDS[1]].update(cvss(CRITICAL_VECTOR))
    code, out = run_main(audit, [], report, review_window)
    assert code == 1 and 'CRITICAL' in out
    critical_line = next(line for line in out.splitlines() if ORJSON_IDS[1] in line)
    assert critical_line.startswith('error: CRITICAL') and 'deferred' not in critical_line


def test_other_unknowns_still_fail_alongside_reviewed_findings(audit, review_window):
    report = milvus_report() + [dep('other', '1', ('PYSEC-new', [], []))]
    code, out = run_main(audit, [], report, review_window)
    assert code == 1 and '1 deferred' in out and 'error: UNKNOWN: other' in out


def test_each_advisory_is_looked_up_once(audit):
    report = [dep('a', '1', ('PYSEC-1', ['GHSA-s'], [])), dep('b', '1', ('PYSEC-2', ['GHSA-s'], []))]
    lookup = Lookup({'GHSA-s': ghsa('LOW')})
    audit.audit('python', set(), runner=FakePipAudit(report), lookup=lookup)
    assert sorted(lookup.calls) == ['GHSA-s', 'PYSEC-1', 'PYSEC-2']


def test_a_failed_audit_exits_2_and_never_passes(audit, monkeypatch):
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)

    def unreachable(vuln_id):
        raise audit.AuditError('OSV lookup of X failed: HTTP 403')

    out = io.StringIO()
    code = audit.main(['--python', 'python'], runner=FakePipAudit(REPORT), lookup=unreachable,
                      out=out)
    assert code == 2
    assert out.getvalue() == ('Dependency audit could not be completed: '
                              'OSV lookup of X failed: HTTP 403\n')


def test_on_github_actions_findings_become_annotations_and_a_summary(audit, monkeypatch, tmp_path):
    summary = tmp_path / 'summary.md'
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(summary))
    report = REPORT + [{'name': 'local', 'skip_reason': '100% local\nbuild'}]
    code, out = run_main(audit, ['--ignore', 'GHSA-gone'], report=report)
    assert code == 1
    assert '::error::CRITICAL: cryptography 46.0.7 PYSEC-c (GHSA-c), fixed in 50.0.0 ' \
           '[GHSA-c (GitHub-reviewed)]' in out
    assert '::warning::MEDIUM: requests 2.32.5' in out
    assert '::warning::--ignore GHSA-gone no longer matches any finding; remove it' in out
    # Workflow-command messages escape %, CR and LF.
    assert '::warning::local was not audited: 100%25 local%0Abuild' in out
    text = summary.read_text(encoding='utf-8')
    assert text.startswith('## Dependency audit\n')
    assert '| critical | cryptography 46.0.7 | PYSEC-c | 50.0.0 | GHSA-c (GitHub-reviewed) |' in text
    assert '| unknown | pyjwt 2.10.1 | PYSEC-u | - | no GitHub rating or CVSS v3 vector |' in text


def test_a_clean_environment_passes_with_a_summary_and_no_table(audit, monkeypatch, tmp_path):
    summary = tmp_path / 'summary.md'
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(summary))
    code, out = run_main(audit, [], report=[dep('starlette', '1.10.0')])
    assert code == 0
    assert out == 'Dependency audit: no finding rated high or above (0 below high), 0 ignored.\n'
    assert summary.read_text(encoding='utf-8') == (
        '## Dependency audit\n\nno finding rated high or above (0 below high), 0 ignored.\n\n')


def test_python_is_required(audit, capsys):
    with pytest.raises(SystemExit) as exc:
        audit.main([])
    assert exc.value.code == 2
    assert '--python' in capsys.readouterr().err


# --- the workflow ---------------------------------------------------------------------

def test_the_workflow_is_blocking_and_runs_on_prs_pushes_and_a_schedule():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))
    triggers = workflow[True]   # YAML 1.1 reads the bare key "on" as True
    assert {'pull_request', 'push', 'schedule'} <= set(triggers)
    job = workflow['jobs']['pip-audit']
    assert 'continue-on-error' not in job
    assert all('continue-on-error' not in step for step in job['steps'])
    audit_step = job['steps'][-1]['run']
    assert 'scripts/dependency_audit.py' in audit_step
    assert '--python "$(command -v python)"' in audit_step
