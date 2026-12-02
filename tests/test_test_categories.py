# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Test-category check in tests/conftest.py (#54, tests/TEST_DESIGN.md section 0).

If this check breaks, nothing else turns red: mislabelled tests simply slip into
the wrong CI pass. These tests pin each rule so a broken check fails loudly.
"""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import conftest

pytestmark = pytest.mark.unit

TESTS_DIR = Path(__file__).resolve().parent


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
    run_hook([fake_item('t::ok', pytest.mark.unit)])


def test_hook_leaves_collect_only_runs_alone():
    # scripts/run_ci_shards.py counts tests with --co; that must never fail here.
    run_hook([fake_item('t::bare')], collectonly=True)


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
    sources = '\n'.join(p.read_text(encoding='utf-8') for p in TESTS_DIR.rglob('*.py'))
    for name in conftest.REAL_DB_FIXTURES:
        assert re.search(rf'^\s*(async\s+)?def {name}\(', sources, re.M), name
