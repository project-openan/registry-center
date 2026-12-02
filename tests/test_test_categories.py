# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Test-category check in tests/conftest.py (#54, tests/TEST_DESIGN.md section 0).

If this check breaks, nothing else turns red: mislabelled tests simply slip into
the wrong CI pass. These tests pin each rule so a broken check fails loudly.
"""

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import conftest

pytestmark = pytest.mark.unit

TESTS_DIR = Path(__file__).resolve().parent

# How a fixture reaches a real database in this suite: it reads the PG_TEST_*,
# MYSQL_TEST_* or GAUSS_TEST_* connection variables, or opens a bolt:// URL for
# Neo4j (tests/TEST_DESIGN.md section 0).
REAL_DB_CONNECTION_MARKERS = ('PG_TEST_', 'MYSQL_TEST_', 'GAUSS_TEST_', 'bolt://')


def source_files():
    return [(p, p.read_text(encoding='utf-8')) for p in sorted(TESTS_DIR.rglob('*.py'))]


def is_fixture(decorator):
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    return ((isinstance(target, ast.Attribute) and target.attr == 'fixture')
            or (isinstance(target, ast.Name) and target.id == 'fixture'))


def fixture_definitions():
    """Yield (path, name, argument names, source) for every fixture under tests/."""
    for path, source in source_files():
        for node in ast.walk(ast.parse(source)):
            if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and any(is_fixture(d) for d in node.decorator_list)):
                yield (path, node.name, {a.arg for a in node.args.args},
                       ast.get_source_segment(source, node) or '')


def fake_item(nodeid, *marks, fixtures=()):
    """Stand-in for a collected item: node id, effective marks, fixture closure."""
    resolved = [m.mark for m in marks]
    return SimpleNamespace(nodeid=nodeid, fixturenames=list(fixtures),
                           iter_markers=lambda: iter(resolved))


def run_hook(items, collectonly=False):
    config = SimpleNamespace(option=SimpleNamespace(collectonly=collectonly))
    conftest.pytest_collection_modifyitems(config, items)


def test_each_single_category_is_accepted():
    items = [fake_item('t::unit', pytest.mark.unit),
             fake_item('t::integration', pytest.mark.integration),
             fake_item('t::performance', pytest.mark.performance)]
    assert conftest.classification_errors(items) == []


def test_missing_category_is_reported():
    problems = conftest.classification_errors([fake_item('t::bare', pytest.mark.skip)])
    assert problems == [
        't::bare: no category marker (unit, integration or performance)']


def test_integration_and_performance_together_is_reported():
    item = fake_item('t::both', pytest.mark.integration, pytest.mark.performance)
    assert conftest.classification_errors([item]) == [
        't::both: marked both integration and performance']


@pytest.mark.parametrize('fixture', sorted(conftest.REAL_DB_FIXTURES))
def test_real_database_fixture_requires_integration(fixture):
    item = fake_item('t::db', pytest.mark.unit, fixtures=['tmp_path', fixture])
    assert conftest.classification_errors([item]) == [
        't::db: uses a real-database fixture but lacks integration']


def test_integration_override_in_a_unit_module_is_accepted():
    # Markers accumulate: a unit module default plus a function-level
    # integration override yields both marks, which is valid.
    item = fake_item('t::override', pytest.mark.unit, pytest.mark.integration,
                     fixtures=['clean_pg_tables'])
    assert conftest.classification_errors([item]) == []


def test_hook_lists_the_first_twenty_problems_and_counts_the_rest():
    items = [fake_item(f't::bare{i}') for i in range(25)]
    with pytest.raises(pytest.UsageError) as excinfo:
        run_hook(items)
    message = str(excinfo.value)
    assert 'tests/TEST_DESIGN.md section 0' in message
    assert len(re.findall(r't::bare\d+: no category marker', message)) == 20
    assert 't::bare19:' in message and 't::bare20:' not in message
    assert message.endswith('... and 5 more')


def test_hook_accepts_a_correctly_classified_collection():
    items = [fake_item('t::ok', pytest.mark.unit)]
    assert run_hook(items) is None
    assert [i.nodeid for i in items] == ['t::ok']  # nothing deselected or dropped


def test_hook_leaves_collect_only_runs_alone():
    # scripts/run_ci_shards.py counts tests with --co; that must never fail here.
    items = [fake_item('t::bare')]
    with pytest.raises(pytest.UsageError):
        run_hook(items)  # the same collection fails a real run ...
    assert run_hook(items, collectonly=True) is None  # ... but not a --co run
    assert [i.nodeid for i in items] == ['t::bare']


def test_hook_is_registered_to_run_before_marker_deselection(request):
    hook = request.config.pluginmanager.hook.pytest_collection_modifyitems
    ours = [i for i in hook.get_hookimpls()
            if i.function is conftest.pytest_collection_modifyitems]
    assert len(ours) == 1
    # Without tryfirst, -m could deselect a bad test before the check sees it.
    assert ours[0].tryfirst


def test_this_real_collected_item_is_classified_by_its_module_default(request):
    assert {m.name for m in request.node.iter_markers()} >= {'unit'}
    assert conftest.classification_errors([request.node]) == []


def test_categories_are_registered_and_markers_are_strict(request):
    markers = request.config.getini('markers')
    registered = {line.split(':', 1)[0].strip() for line in markers}
    assert set(conftest.TEST_CATEGORIES) <= registered
    assert '--strict-markers' in request.config.getini('addopts')


def test_every_real_database_fixture_name_is_defined():
    # A misspelt name here would silently switch the rule off.
    defined = {name for _, name, _, _ in fixture_definitions()}
    assert conftest.REAL_DB_FIXTURES <= defined, conftest.REAL_DB_FIXTURES - defined


def test_every_fixture_that_connects_to_a_database_is_covered():
    # The reverse direction: a new fixture that opens a real database connection
    # must be listed in REAL_DB_FIXTURES or build on a listed one; otherwise a
    # unit-marked test could use it and pass the check.
    uncovered = [
        f'{path.relative_to(TESTS_DIR)}::{name}'
        for path, name, args, source in fixture_definitions()
        if any(m in source for m in REAL_DB_CONNECTION_MARKERS)
        and name not in conftest.REAL_DB_FIXTURES
        and not args & conftest.REAL_DB_FIXTURES
    ]
    assert uncovered == []


def test_connection_scan_finds_the_known_base_fixtures():
    # Keeps the scan above honest: if the convention changed, it would find nothing.
    connecting = {name for _, name, _, source in fixture_definitions()
                  if any(m in source for m in REAL_DB_CONNECTION_MARKERS)}
    assert {'pg_config', 'mysql_config', 'real_neo4j_driver'} <= connecting


def test_no_test_pulls_a_real_database_fixture_through_getfixturevalue():
    # request.getfixturevalue() is invisible to item.fixturenames, so a database
    # fixture fetched that way would bypass the check (TEST_DESIGN.md section 0).
    pattern = re.compile(r'getfixturevalue\(\s*[\'"](\w+)[\'"]')
    offenders = [f'{path.relative_to(TESTS_DIR)}: {name}'
                 for path, source in source_files() if path.name != Path(__file__).name
                 for name in pattern.findall(source)
                 if name in conftest.REAL_DB_FIXTURES]
    assert offenders == []
