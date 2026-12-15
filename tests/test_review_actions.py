# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0
#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

"""One review rule set for the REST API, the internal service and the CLI.

The two surfaces used to disagree: the CLI approved without a remark, recorded
``admin`` as the operator, ignored the audit trail of REST reviews and could
not reject or deprecate at all. These cases pin the shared behaviour: a remark
is always required, every attempt is audited, the operator is recorded, and
the same four actions are available wherever a review is started.
"""

import getpass
import json
from argparse import ArgumentParser
from types import SimpleNamespace
from unittest import mock

import pytest
from a2a.types import AgentCard
from fastapi.testclient import TestClient

from agent_registry import broadcast as broadcast_module
from agent_registry import server as server_module
from agent_registry.broadcast.event_bus import EventBus
from agent_registry.broadcast.outbox import SqlOutbox
from agent_registry.broadcast.subscriptions import SqlSubscriptionStore
from agent_registry.core import RegistryCore
from agent_registry.internal.handlers.review_handler import (
    ApprovalHandler,
    DeprecateHandler,
    RejectHandler,
    UnpublishHandler,
)
from agent_registry.cli.commands import agent as agent_module
from agent_registry.cli.commands.agent import (
    ApprovalCommand,
    DeprecateCommand,
    RejectCommand,
    UnpublishCommand,
)
from agent_registry.cli.uds_client import UDSClient
from common.custom.custom_handle import HandlerRegistry
from common.custom.interface_type import InterfaceType
from common.log.audit_logger import OperationName, OperationResult

pytestmark = pytest.mark.unit

BASE = '/rest/v1/registry-center/agent-cards'
APPROVAL = {'agent_name': 'a1', 'organization': 'org1', 'remark': 'looked fine', 'user_name': 'alice'}


def card_body(name='pending', org='org', description='test'):
    return {'name': name, 'description': description, 'version': '1',
            'provider': {'organization': org, 'url': 'https://example.com'},
            'capabilities': {},
            'supportedInterfaces': [{'url': 'https://example.test/a2a', 'protocolBinding': 'JSONRPC'}]}


def card(name='pending', org='org', description='test'):
    return AgentCard(name=name, description=description, version='1',
                     provider={'organization': org, 'url': 'https://example.com'},
                     capabilities={},
                     supported_interfaces=[{'url': 'https://example.test/a2a', 'protocol_binding': 'JSONRPC'}])


class _OkValidator:
    """Signature validation is not under test here."""

    async def validate_agent_card_async(self, agent):
        return SimpleNamespace(is_valid=True, error_message='')


class _AuditRecorder:
    def __init__(self):
        self.entries = []

    async def handle(self, payload):
        self.entries.append(payload)


@pytest.fixture
def audit(monkeypatch):
    recorder = _AuditRecorder()
    key = InterfaceType.AUDIT.value
    previous = HandlerRegistry._instances.get(key)
    HandlerRegistry._instances[key] = recorder
    monkeypatch.setattr(server_module, 'audit_handle', recorder)
    yield recorder
    if previous is None:
        HandlerRegistry._instances.pop(key, None)
    else:
        HandlerRegistry._instances[key] = previous


@pytest.fixture
def client(tmp_path, monkeypatch, audit):
    core = RegistryCore(use_vectordb=False, persistence_mode='sqlite',
                        persistence_conf={'sqlite.path': str(tmp_path / 'registry.db')})
    previous_broadcast = broadcast_module._service
    broadcast_module._service = broadcast_module.BroadcastService(
        SqlOutbox(core.storage), SqlSubscriptionStore(core.storage), {'broadcast.enabled': 'false'})
    monkeypatch.setattr('agent_registry.core.get_event_bus', lambda: EventBus(SqlOutbox(core.storage)))
    monkeypatch.setattr('common.custom.custom_handle.get_registry', lambda: core)
    monkeypatch.setattr(server_module, 'OWNER_ISOLATION_ENABLED', False)
    monkeypatch.setattr(server_module, 'config', dict(server_module.config))
    server_module.config['file.path'] = str(tmp_path / 'agentcard.json')
    overrides = {
        server_module.get_registry: lambda: core,
        server_module.get_signature_validator: lambda: _OkValidator(),
        server_module.get_registry_signer: lambda: None,
    }
    server_module.app.dependency_overrides.update(overrides)
    try:
        yield TestClient(server_module.app), core
    finally:
        for dependency in overrides:
            server_module.app.dependency_overrides.pop(dependency, None)
        broadcast_module._service = previous_broadcast
        core.close()


@pytest.fixture
def registry():
    """A pending, complete card behind the internal-service handlers."""
    registry = mock.Mock()
    registry.find_by_key.return_value = card()
    registry.get_status.return_value = 'registered'
    registry.update_status.return_value = True
    return registry


@pytest.fixture
def operation_log(tmp_path, monkeypatch):
    path = tmp_path / 'operation_log.jsonl'
    monkeypatch.setattr('agent_registry.internal.handlers.review_handler.operation_log_path',
                        lambda: str(path))
    return path


# ---------- REST API ----------

def test_unpublish_returns_a_published_card_to_pending_review(client):
    http, core = client
    core.register_with_status(card(name='live'), initial_status='published')

    response = http.post(f'{BASE}/org/live/unpublish', json={'remark': 'needs another look'})

    assert response.status_code == 200
    assert response.json() == {'status': 'success', 'publishStatus': 'registered'}
    assert core.get_status('live', 'org') == 'registered'
    assert http.get(f'{BASE}/org/live').json()['agentCards'] == []
    trail = http.get(f'{BASE}/org/live/review-status').json()['last_transition']
    assert (trail['from_status'], trail['to_status'], trail['reason']) == \
        ('published', 'registered', 'needs another look')


def test_unpublish_requires_remark(client):
    http, core = client
    core.register_with_status(card(name='live'), initial_status='published')

    response = http.post(f'{BASE}/org/live/unpublish', json={'remark': '  '})

    assert response.status_code == 400
    assert core.get_status('live', 'org') == 'published'


def test_unpublish_of_a_rejected_card_conflicts(client):
    http, core = client
    core.register_with_status(card(), initial_status='rejected')

    response = http.post(f'{BASE}/org/pending/unpublish', json={'remark': 'x'})

    assert response.status_code == 409
    assert core.get_status('pending', 'org') == 'rejected'


def test_review_actions_are_audited_with_their_remark(client, audit):
    http, core = client
    core.register_with_status(card(), initial_status='registered')

    for action, remark in (('publish', 'approved'), ('unpublish', 'recheck'),
                           ('reject', 'issues found'), ('deprecate', 'retired')):
        assert http.post(f'{BASE}/org/pending/{action}', json={'remark': remark}).status_code == 200

    audited = [(entry['operation_name'], entry['details']['remark'], entry['result'])
               for entry in audit.entries if entry['result'] == OperationResult.SUCCESS]
    assert audited == [
        (OperationName.APPROVE_AGENT, 'approved', OperationResult.SUCCESS),
        (OperationName.UNPUBLISH_AGENT, 'recheck', OperationResult.SUCCESS),
        (OperationName.REJECT_AGENT, 'issues found', OperationResult.SUCCESS),
        (OperationName.DEPRECATE_AGENT, 'retired', OperationResult.SUCCESS),
    ]


def test_review_records_the_verified_caller_as_operator(client, monkeypatch):
    http, core = client
    core.register_with_status(card(), initial_status='registered')
    monkeypatch.setattr(server_module, '_caller_identity',
                        lambda request: SimpleNamespace(verified=True, owner='reviewer-cn'))

    http.post(f'{BASE}/org/pending/publish', json={'remark': 'approved'})

    assert core.get_status_history('pending', 'org')[0]['operator'] == 'reviewer-cn'


def test_deprecated_card_cannot_be_updated(client):
    http, core = client
    core.register_with_status(card(name='old'), initial_status='published')
    http.post(f'{BASE}/org/old/deprecate', json={'remark': 'retired'})
    body = {'agentCards': [card_body(name='old', description='changed')]}

    response = http.put(f'{BASE}/org/old', json=body)

    assert response.status_code == 409
    assert core.find_by_key('old', 'org').description == 'test'


# ---------- internal service (CLI transport) ----------

def test_internal_approval_does_not_depend_on_the_approval_switch(registry, audit, operation_log):
    result = ApprovalHandler().handle(APPROVAL, registry, {'agent_approval_enabled': 'false'})

    assert result['success'] is True
    assert result['data'] == {'agent_name': 'a1', 'organization': 'org1', 'status': 'published'}
    registry.update_status.assert_called_once_with('a1', 'org1', 'published',
                                                   reason='looked fine', operator='alice')
    assert audit.entries[0]['result'] == OperationResult.SUCCESS
    assert audit.entries[0]['user_name'] == 'alice'
    assert json.loads(operation_log.read_text(encoding='utf-8'))['action'] == 'publish_review'


def test_internal_review_requires_a_remark(registry, audit, operation_log):
    result = ApprovalHandler().handle({**APPROVAL, 'remark': ' '}, registry, {})

    assert result['success'] is False
    assert result['error'] == 'Review remark is required'
    registry.update_status.assert_not_called()


def test_internal_review_defaults_the_operator_to_the_service_account(registry, audit, operation_log):
    result = ApprovalHandler().handle({k: v for k, v in APPROVAL.items() if k != 'user_name'},
                                      registry, {})

    assert result['success'] is True
    registry.update_status.assert_called_once_with('a1', 'org1', 'published',
                                                   reason='looked fine', operator=getpass.getuser())


def test_internal_approval_of_a_published_card_changes_nothing(registry, audit, operation_log):
    registry.get_status.return_value = 'published'

    result = ApprovalHandler().handle(APPROVAL, registry, {})

    assert result['success'] is True
    registry.update_status.assert_not_called()


@pytest.mark.parametrize('handler_class, current, target', [
    (RejectHandler, 'registered', 'rejected'),
    (DeprecateHandler, 'published', 'deprecated'),
    (UnpublishHandler, 'published', 'registered'),
])
def test_internal_review_actions_share_the_transition(handler_class, current, target,
                                                      registry, audit, operation_log):
    registry.get_status.return_value = current
    result = handler_class().handle(APPROVAL, registry, {})

    assert result['success'] is True
    registry.update_status.assert_called_once_with('a1', 'org1', target,
                                                   reason='looked fine', operator='alice')


# ---------- CLI commands ----------

@pytest.mark.parametrize('command_class', [ApprovalCommand, RejectCommand, DeprecateCommand, UnpublishCommand])
def test_review_commands_require_a_remark(command_class):
    command = command_class()
    parser = ArgumentParser(prog=command.name, add_help=False)
    command.add_arguments(parser)

    with pytest.raises(SystemExit):
        parser.parse_args(['-n', 'a1', '-o', 'org1'])


@pytest.mark.parametrize('command_class, action', [
    (ApprovalCommand, 'publish'),
    (RejectCommand, 'reject'),
    (DeprecateCommand, 'deprecate'),
    (UnpublishCommand, 'unpublish'),
])
def test_review_command_sends_action_remark_and_operator(command_class, action, monkeypatch):
    command = command_class()
    client = mock.Mock()
    client.review_action.return_value = {'success': True, 'data': {'status': 'x'}}
    monkeypatch.setattr(agent_module, 'get_uds_client', lambda: client)
    parser = ArgumentParser(prog=command.name, add_help=False)
    command.add_arguments(parser)

    exit_code = command.execute(parser.parse_args(
        ['-n', 'a1', '-o', 'org1', '--remark', 'bad schema', '--format', 'json']))

    assert exit_code == 0
    client.review_action.assert_called_once_with(action, 'a1', 'org1', 'bad schema')


def test_client_reports_the_login_and_keeps_the_approval_action_name(monkeypatch):
    client = UDSClient()
    monkeypatch.setattr(client, 'send_request', mock.Mock(return_value={'success': True}))

    client.review_action('publish', 'a1', 'org1', 'looks good')
    client.review_action('reject', 'a1', 'org1', 'bad schema', user_name='alice')

    assert client.send_request.call_args_list == [
        mock.call('approval', {'agent_name': 'a1', 'organization': 'org1',
                              'remark': 'looks good', 'user_name': getpass.getuser()}),
        mock.call('reject', {'agent_name': 'a1', 'organization': 'org1',
                             'remark': 'bad schema', 'user_name': 'alice'}),
    ]


def test_unpublish_applies_to_published_cards_only(registry, audit, operation_log):
    registry.get_status.return_value = 'rejected'

    result = UnpublishHandler().handle(APPROVAL, registry, {})

    assert result['success'] is False
    assert result['error'] == 'Invalid review transition'
    registry.update_status.assert_not_called()

