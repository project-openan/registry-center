# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Discovery hides published cards that consumers cannot dispatch to (#105).

Registration, update and publish refuse a card without capabilities, without
supportedInterfaces or with an interface lacking a protocolBinding. A card
stored before that check may still be published; every discovery route on both
ports must hide it the way it hides a pending card, while the management list
keeps it so an operator can repair it with PUT or remove it with DELETE.

The routes run against a real SQLite registry, the default handlers and a
stubbed selection model, so each request takes the path it takes in a
deployment.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest
from a2a.types import AgentCard
from fastapi.testclient import TestClient
from loguru import logger

from agent_registry import server
from agent_registry.broadcast.event_bus import EventBus
from agent_registry.broadcast.outbox import SqlOutbox
from agent_registry.core import RegistryCore
from agent_registry.integration import app as integration
from agent_registry.model import validated_agentcard

pytestmark = pytest.mark.unit

BASE = '/rest/v1/registry-center/agent-cards'
LAYER = '/rest/v1/registry-center/agent-cards-with-layer'
INT_BASE = '/integration/v1/agent-cards'
INT_LAYER = '/integration/v1/agent-cards-with-layer'
ORG = 'Org-A'
WARNING_TEXT = 'Hiding incomplete agent card from discovery'


def complete_card(name='Complete'):
    return AgentCard(name=name, provider={'organization': ORG, 'url': 'https://example.test'},
                     description='complete agent', version='1.0.0', capabilities={},
                     supported_interfaces=[{'url': 'https://example.test/a2a',
                                            'protocol_binding': 'JSONRPC'}])


def legacy_card(name='Legacy'):
    """A card as it could be stored before #105: no capabilities, no interfaces."""
    return AgentCard(name=name, provider={'organization': ORG, 'url': 'https://example.test'},
                     description='legacy agent', version='1.0.0')


@pytest.fixture
def core(tmp_path, monkeypatch):
    core = RegistryCore(use_vectordb=False, persistence_mode='sqlite',
                        persistence_conf={'sqlite.path': str(tmp_path / 'registry.db')})
    bus = EventBus(SqlOutbox(core.storage))
    monkeypatch.setattr('agent_registry.core.get_event_bus', lambda: bus)
    monkeypatch.setattr('common.custom.custom_handle.get_registry', lambda: core)
    monkeypatch.setattr(integration, 'get_registry_dependency', lambda: core)
    monkeypatch.setattr(integration, 'audit_integration', AsyncMock())
    monkeypatch.setattr(server, 'OWNER_ISOLATION_ENABLED', False)
    monkeypatch.setattr(validated_agentcard, '_hidden_incomplete_reported', set())
    monkeypatch.setitem(server.config, 'agent_approval_enabled', 'false')
    server.app.dependency_overrides[server.get_registry] = lambda: core
    # The selection model names every candidate; the filter must still drop
    # the incomplete one.
    model = MagicMock()
    model.ask_llm.return_value = ('', f'[{{"name":"Complete","organization":"{ORG}"}},'
                                      f'{{"name":"Legacy","organization":"{ORG}"}}]')
    core._llm = model
    guards = [route.dependant.dependencies[0].call for route in integration.integration_app.routes
              if getattr(route, 'path', '').startswith((INT_BASE, INT_LAYER))
              and route.dependant.dependencies]
    for guard in guards:
        integration.integration_app.dependency_overrides[guard] = lambda: MagicMock()
    core.register_with_status(complete_card(), initial_status='published', layer='ServiceLayer')
    core.register_with_status(legacy_card(), initial_status='published', layer='ServiceLayer')
    yield core
    for guard in guards:
        integration.integration_app.dependency_overrides.pop(guard, None)
    server.app.dependency_overrides.clear()
    core.close()


@pytest.fixture
def main():
    return TestClient(server.app, raise_server_exceptions=False)


@pytest.fixture
def side():
    return TestClient(integration.integration_app, raise_server_exceptions=False)


@pytest.fixture
def warnings():
    captured = []
    sink = logger.add(lambda message: captured.append(str(message)), level='WARNING')
    yield captured
    logger.remove(sink)


def names(response, key='agentCards'):
    assert response.status_code == 200, response.text
    items = response.json()[key]
    return sorted(item['agentCard']['name'] if 'agentCard' in item else item['name']
                  for item in items)


LIST_ROUTES = {
    'main list': lambda main, side: main.get(BASE),
    'main exact by name': lambda main, side: main.get(BASE, params={'name': 'Legacy'}),
    'main exact by organization': lambda main, side: main.get(BASE, params={'organization': ORG}),
    'main semantic': lambda main, side: main.post(f'{BASE}/semantic-query', json={'task': 'probe'}),
    'integration list': lambda main, side: side.get(INT_BASE),
    'integration semantic': lambda main, side: side.post(f'{INT_BASE}/semantic-query',
                                                         json={'task': 'probe'}),
}
LAYER_ROUTES = {
    'main layer list': lambda main, side: main.post(LAYER, json={}),
    'main layer semantic': lambda main, side: main.post(f'{LAYER}/semantic-query',
                                                        json={'task': 'probe'}),
    'integration layer list': lambda main, side: side.post(INT_LAYER, json={}),
    'integration layer semantic': lambda main, side: side.post(f'{INT_LAYER}/semantic-query',
                                                               json={'task': 'probe'}),
}


@pytest.mark.parametrize('route', list(LIST_ROUTES))
def test_list_and_query_routes_hide_the_incomplete_card(core, main, side, route):
    expected = [] if route == 'main exact by name' else ['Complete']
    assert names(LIST_ROUTES[route](main, side)) == expected


@pytest.mark.parametrize('route', list(LAYER_ROUTES))
def test_layer_routes_hide_the_incomplete_card(core, main, side, route):
    assert names(LAYER_ROUTES[route](main, side), key='agents') == ['Complete']


@pytest.mark.parametrize('route', ['main semantic', 'integration semantic',
                                   'main layer semantic', 'integration layer semantic'])
def test_semantic_candidates_leave_out_the_incomplete_card(core, main, side, route):
    """Pending cards never reach the selection prompt; incomplete ones must not
    either, or they could take one of the top_n selections and then be dropped."""
    (LIST_ROUTES | LAYER_ROUTES)[route](main, side)
    prompt = str(core._llm.ask_llm.call_args)
    assert 'Complete' in prompt
    assert 'Legacy' not in prompt


def test_single_card_routes_hide_the_incomplete_card(core, main, side):
    assert names(main.get(f'{BASE}/{ORG}/Legacy')) == []
    assert names(side.get(f'{INT_BASE}/{ORG}/Legacy')) == []
    assert main.get(f'{LAYER}/{ORG}/Legacy').status_code == 404
    assert side.get(f'{INT_LAYER}/{ORG}/Legacy').status_code == 404
    # The complete card next to it is unaffected.
    assert names(main.get(f'{BASE}/{ORG}/Complete')) == ['Complete']
    assert names(side.get(f'{INT_BASE}/{ORG}/Complete')) == ['Complete']
    assert main.get(f'{LAYER}/{ORG}/Complete').status_code == 200
    assert side.get(f'{INT_LAYER}/{ORG}/Complete').status_code == 200


def test_management_list_keeps_the_incomplete_card(core, main):
    manage = main.get(f'{BASE}/manage')
    assert manage.status_code == 200, manage.text
    assert sorted(card['name'] for card in manage.json()['agentCards']) == ['Complete', 'Legacy']


def test_hidden_card_is_logged_once_across_reads(core, main, side, warnings):
    for read in list(LIST_ROUTES.values()) + list(LAYER_ROUTES.values()):
        read(main, side)
    main.get(f'{BASE}/{ORG}/Legacy')
    main.get(f'{LAYER}/{ORG}/Legacy')

    reports = [line for line in warnings if WARNING_TEXT in line]
    assert len(reports) == 1
    assert 'name=Legacy, org=Org-A' in reports[0]
    assert 'Agent capabilities are required.' in reports[0]


@pytest.mark.parametrize('route', ['main semantic', 'integration semantic',
                                   'main layer semantic', 'integration layer semantic'])
def test_semantic_only_caller_still_gets_the_warning(core, main, side, warnings, route):
    """The candidate filter drops the card before any route-level check runs, so
    it must report the card itself; otherwise a caller that only uses semantic
    discovery would never see why a card is missing."""
    (LIST_ROUTES | LAYER_ROUTES)[route](main, side)
    reports = [line for line in warnings if WARNING_TEXT in line]
    assert len(reports) == 1
    assert 'name=Legacy, org=Org-A' in reports[0]


def test_pending_incomplete_card_is_not_reported(core, main, warnings):
    """A pending card is already hidden by its status; reporting it as
    incomplete on every read would add noise for a card nobody can discover."""
    core.register_with_status(legacy_card('PendingLegacy'), initial_status='registered')
    main.get(BASE)
    assert not [line for line in warnings if 'PendingLegacy' in line]


def test_repaired_card_is_discoverable_again(core, main):
    """Once the stored card is complete (PUT stores it through RegistryCore.update
    after validation, covered in test_server_coverage), discovery returns it."""
    assert core.update('Legacy', ORG, {
        'name': 'Legacy', 'provider': {'organization': ORG, 'url': 'https://example.test'},
        'description': 'legacy agent', 'version': '1.0.0', 'capabilities': {},
        'supportedInterfaces': [{'url': 'https://example.test/a2a', 'protocolBinding': 'JSONRPC'}],
    })
    assert names(main.get(BASE)) == ['Complete', 'Legacy']
