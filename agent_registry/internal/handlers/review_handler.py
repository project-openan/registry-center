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

"""Review actions of the internal service: one handler per action, one rule set.

The handlers add nothing to the rules in ``agent_registry.review``; they only
carry the operator reported by the CLI and translate a refusal into the
response shape the command line expects.
"""

import asyncio
import getpass
from typing import Any, Dict

from agent_registry.internal.handlers.base_handler import BaseUDSHandler
from agent_registry.internal.protocols.response import InternalResponse
from agent_registry.review import (
    REVIEW_AUDIT_OPERATIONS,
    ReviewError,
    apply_review_action,
    operation_log_path as review_log_path,
)
from common.custom.custom_handle import HandlerRegistry
from common.custom.interface_type import InterfaceType
from common.log.audit_logger import LogLevel, OperationResult, OperatorObject

MISSING_PARAMS = "Missing required params: agent_name or organization"


def operation_log_path() -> str:
    """Review trail location for actions started through the internal service."""
    return review_log_path()


class ReviewActionHandler(BaseUDSHandler):
    """Applies one review action with the rules shared with the REST API."""

    action: str = ''
    label: str = ''

    def handle(self, params: Dict[str, Any], registry, config) -> Dict[str, Any]:
        agent_name = params.get('agent_name')
        organization = params.get('organization')
        # The CLI reports the login running it; a caller that sends nothing is
        # attributed to the account running the service.
        operator = str(params.get('user_name') or '').strip() or getpass.getuser()
        if not agent_name or not organization:
            asyncio.run(self._audit_missing_params(agent_name, organization, operator))
            return InternalResponse(success=False, error=MISSING_PARAMS).model_dump()
        try:
            result = asyncio.run(apply_review_action(
                registry, agent_name, organization, self.action,
                remark=params.get('remark'), operator=operator,
                client_ip='internal', operation_log=operation_log_path()))
        except ReviewError as exc:
            return InternalResponse(success=False, error=exc.error, message=exc.message).model_dump()
        return InternalResponse(
            success=True,
            message=f"Agent {self.label.lower()} successful",
            data={key: result[key] for key in ('agent_name', 'organization', 'status')},
        ).model_dump()

    async def _audit_missing_params(self, agent_name, organization, operator: str) -> None:
        audit_handle = HandlerRegistry.get_handler(InterfaceType.AUDIT)
        await audit_handle.handle({
            "operation_name": REVIEW_AUDIT_OPERATIONS[self.action],
            "level": LogLevel.MINOR,
            "result": OperationResult.FAILURE,
            "object_name": OperatorObject.AGENT,
            "details": {"agentName": agent_name, "organization": organization,
                        "message": MISSING_PARAMS},
            "client_ip": "internal",
            "user_name": operator,
        })


class ApprovalHandler(ReviewActionHandler):
    """Approve a pending card: ``registered`` -> ``published``."""

    action = 'publish'
    label = 'Approval'


class RejectHandler(ReviewActionHandler):
    """Reject a pending card: ``registered`` -> ``rejected``."""

    action = 'reject'
    label = 'Rejection'


class DeprecateHandler(ReviewActionHandler):
    """Deprecate a card; the status is terminal."""

    action = 'deprecate'
    label = 'Deprecation'


class UnpublishHandler(ReviewActionHandler):
    """Take a published card back to pending review: ``published`` -> ``registered``."""

    action = 'unpublish'
    label = 'Unpublish'
