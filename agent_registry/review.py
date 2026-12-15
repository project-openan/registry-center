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

"""Review actions shared by the REST API and the internal service.

Whichever surface starts a review, the same rules apply: the remark is
required, an illegal transition or an incomplete card is refused before
anything is written, and every attempt is appended to the operation log and
the audit log together with the operator who made it.
"""

import json
import pathlib
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from loguru import logger

from agent_registry.model.validated_agentcard import incomplete_card_reason
from agent_registry.status import (
    DEPRECATED_STATUS,
    DISCOVERABLE_STATUS,
    PENDING_STATUS,
    REJECTED_STATUS,
    normalize_status,
)
from common.custom.custom_handle import HandlerRegistry
from common.custom.interface_type import InterfaceType
from common.log.audit_logger import LogLevel, OperationName, OperationResult, OperatorObject

#: Review action -> status the card ends in.
REVIEW_ACTIONS = {
    'publish': DISCOVERABLE_STATUS,
    'reject': REJECTED_STATUS,
    'deprecate': DEPRECATED_STATUS,
    'unpublish': PENDING_STATUS,
}

#: Statuses a review action may start from. Repeating the status a card
#: already has is an idempotent no-op; ``deprecated`` accepts no action.
#: A rejected card returns to pending only through its owner's resubmission.
REVIEW_SOURCES = {
    'publish': frozenset({PENDING_STATUS}),
    'reject': frozenset({PENDING_STATUS}),
    'deprecate': frozenset({PENDING_STATUS, DISCOVERABLE_STATUS, REJECTED_STATUS}),
    'unpublish': frozenset({DISCOVERABLE_STATUS}),
}

#: Audit entry written for each action.
REVIEW_AUDIT_OPERATIONS = {
    'publish': OperationName.APPROVE_AGENT,
    'reject': OperationName.REJECT_AGENT,
    'deprecate': OperationName.DEPRECATE_AGENT,
    'unpublish': OperationName.UNPUBLISH_AGENT,
}

# Stable refusal codes; each caller maps them to its own presentation.
REMARK_REQUIRED = 'remark_required'
NOT_FOUND = 'not_found'
INVALID_TRANSITION = 'invalid_transition'
INCOMPLETE_CARD = 'incomplete_card'
UPDATE_FAILED = 'update_failed'


class ReviewError(Exception):
    """A refused review action.

    ``code`` is stable so a caller can map it (HTTP status, CLI exit code);
    ``error`` is a short title and ``message`` the operator-facing detail.
    """

    def __init__(self, code: str, error: str, message: str):
        super().__init__(message)
        self.code = code
        self.error = error
        self.message = message


def operation_log_path(config: Optional[dict] = None) -> str:
    """Location of the review trail, kept next to the card data file."""
    if config is None:
        from common.util.app_config import get_conf
        config = get_conf()
    data_file = config.get('file.path', 'data/agentcard.json')
    return str(pathlib.Path(data_file).parent / 'operation_log.jsonl')


def append_operation_log(log_path: str, action: str, operator: str,
                         detail: Dict[str, Any]) -> None:
    """Append one review action to the JSONL trail; a failing write never blocks the action."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "operator": operator,
        **detail,
    }
    try:
        pathlib.Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + '\n')
        logger.info(f"Operation log recorded: {entry['action']} {detail} by {operator}")
    except Exception as exc:
        logger.error(f"Failed to write operation log: {exc}")


def _refusal_message(name: str, action: str, current: str) -> str:
    normalized = normalize_status(current)
    if normalized == DEPRECATED_STATUS:
        return f"Agent '{name}' is deprecated (terminal state); register it again as a new card"
    if normalized == REJECTED_STATUS:
        return (f"Agent '{name}' is in '{current}' status and cannot move to "
                f"'{REVIEW_ACTIONS[action]}': a rejected card must be resubmitted "
                f"(card update) before it is reviewed again")
    return (f"Review action '{action}' does not apply to a card in '{current}' status; "
            f"it starts from: {sorted(REVIEW_SOURCES[action])}")


async def apply_review_action(registry, name: str, organization: str, action: str, *, remark: str,
                              operator: str, client_ip: str = '', audit_handle=None,
                              operation_log: Optional[str] = None) -> Dict[str, Any]:
    """Apply publish, reject, deprecate or unpublish with the shared review rules.

    ``operator`` is recorded in the card's status history, the operation log
    and the audit log. ``audit_handle`` and ``operation_log`` default to the
    configured audit handler and trail location.
    """
    target = REVIEW_ACTIONS[action]
    details = {"agentName": name, "organization": organization}
    if audit_handle is None:
        audit_handle = HandlerRegistry.get_handler(InterfaceType.AUDIT)

    async def record(success: bool, message: str = '') -> None:
        payload = dict(details, remark=remark)
        if message:
            payload['message'] = message
        await audit_handle.handle({
            "operation_name": REVIEW_AUDIT_OPERATIONS[action],
            "level": LogLevel.MINOR,
            "result": OperationResult.SUCCESS if success else OperationResult.FAILURE,
            "object_name": OperatorObject.AGENT,
            "details": payload,
            "client_ip": client_ip,
            "user_name": operator,
        })

    remark = str(remark or '').strip()
    if not remark:
        await record(False, 'Review remark is required')
        raise ReviewError(REMARK_REQUIRED, 'Review remark is required',
                          'Review remark is required')
    current = registry.get_status(name, organization)
    card = registry.find_by_key(name, organization)
    if current is None or card is None:
        await record(False, 'Agent not found')
        raise ReviewError(NOT_FOUND, 'Agent not found',
                          f"Agent '{name}' from organization '{organization}' not found")
    normalized = normalize_status(current)
    if normalized == DEPRECATED_STATUS or (
            normalized not in REVIEW_SOURCES[action] and normalized != target):
        message = _refusal_message(name, action, current)
        await record(False, message)
        raise ReviewError(INVALID_TRANSITION, 'Invalid review transition', message)
    changed = normalized != target
    if changed and target == DISCOVERABLE_STATUS:
        reason = incomplete_card_reason(card)
        if reason is not None:
            message = f"The agent card cannot be published until it is updated: {reason}"
            await record(False, message)
            raise ReviewError(INCOMPLETE_CARD, 'Incomplete agent card', message)
    if not changed:
        # Repeating the current status is an idempotent no-op: nothing is
        # written and no history entry is added.
        await record(True)
        logger.info(f"Review action {action}: {organization}/{name} is already {target}")
        return {"agent_name": name, "organization": organization, "status": target, "changed": False}

    try:
        updated = registry.update_status(name, organization, target, reason=remark, operator=operator)
    except Exception as exc:
        await record(False, 'Failed to update agent status')
        raise ReviewError(UPDATE_FAILED, str(exc) or 'Failed to update agent status',
                          'Failed to update agent status') from exc
    if not updated:
        await record(False, 'Failed to update agent status')
        raise ReviewError(UPDATE_FAILED, 'Failed to update agent status',
                          f"Agent '{name}' status was not changed to {target}")
    append_operation_log(operation_log or operation_log_path(), f'{action}_review', operator, {
        'agent_name': name,
        'organization': organization,
        'from_status': current,
        'to_status': target,
        'remark': remark,
    })
    logger.info(f"Review action {action}: {organization}/{name} {current} -> {target} by {operator}")
    await record(True)
    return {"agent_name": name, "organization": organization, "status": target, "changed": True}
