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

import asyncio
from typing import Dict, Any
from loguru import logger

from agent_registry.internal.handlers.base_handler import BaseUDSHandler
from agent_registry.internal.protocols.response import InternalResponse
from agent_registry.model.validated_agentcard import incomplete_card_reason
from agent_registry.status import (
    DISCOVERABLE_STATUS, REJECTED_STATUS, DEPRECATED_STATUS, can_transition, normalize_status,
)
from common.custom.custom_handle import HandlerRegistry
from common.custom.interface_type import InterfaceType
from common.log.audit_logger import LogLevel, OperationName, OperationResult, OperatorObject


class ApprovalHandler(BaseUDSHandler):
    def handle(self, params: Dict[str, Any], registry, config) -> Dict[str, Any]:
        agent_name = params.get('agent_name')
        organization = params.get('organization')
        user_name = params.get('user_name', 'admin')  # CLI操作默认为admin
        # Optional review remark: recorded as the reason for the approval.
        remark = str(params.get('remark') or '').strip() or 'approved via CLI'

        details = {
            "agentName": agent_name,
            "organization": organization
        }
        
        audit_handle = HandlerRegistry.get_handler(InterfaceType.AUDIT)
        
        if not agent_name or not organization:
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            return InternalResponse(
                success=False,
                error="Missing required params: agent_name or organization"
            ).model_dump()
        
        approval_enabled = config.get('agent_approval_enabled', 'false')
        if approval_enabled != 'true':
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            return InternalResponse(
                success=False,
                error="Approval function is disabled",
                message="Cannot approve agent when agent_approval_enabled=false"
            ).model_dump()
        
        agent = registry.find_by_key(agent_name, organization)
        if not agent:
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            return InternalResponse(
                success=False,
                error="Agent not found",
                message=f"Agent '{agent_name}' from organization '{organization}' not found"
            ).model_dump()
        
        current_status = registry.get_status(agent_name, organization)
        normalized = normalize_status(current_status)
        if normalized == DISCOVERABLE_STATUS:
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            return InternalResponse(
                success=False,
                error="Agent already published",
                message=f"Agent '{agent_name}' is already in published status"
            ).model_dump()
        if normalized == DEPRECATED_STATUS:
            # Terminal state (Requirement 30): a deprecated card cannot be
            # revived; recovery equals registering it again as a new record.
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            return InternalResponse(
                success=False,
                error="Agent is deprecated",
                message=f"Agent '{agent_name}' is deprecated (terminal state); "
                        f"register it again to make it discoverable"
            ).model_dump()
        if not can_transition(current_status, DISCOVERABLE_STATUS):
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            return InternalResponse(
                success=False,
                error="Invalid review transition",
                message=f"Agent '{agent_name}' is in '{current_status}' status; "
                        f"a rejected card must be resubmitted (card update) before approval"
            ).model_dump()
        # Same check as the REST publish endpoint (#105): a card stored before
        # required fields were enforced must be completed before approval.
        incomplete = incomplete_card_reason(agent)
        if incomplete is not None:
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            return InternalResponse(
                success=False,
                error="Incomplete agent card",
                message=f"Agent '{agent_name}' cannot be published until it is updated: {incomplete}"
            ).model_dump()

        try:
            updated = registry.update_status(
                agent_name, organization, DISCOVERABLE_STATUS,
                reason=remark, operator=user_name)
            if not updated:
                asyncio.run(audit_handle.handle({
                    "operation_name": OperationName.APPROVE_AGENT,
                    "level": LogLevel.MINOR,
                    "result": OperationResult.FAILURE,
                    "object_name": OperatorObject.AGENT,
                    "details": details,
                    "client_ip": "internal",
                    "user_name": user_name
                }))
                logger.error(f"Failed to approve agent: {agent_name} ({organization}) - status update rejected")
                return InternalResponse(
                    success=False,
                    error="Failed to update agent status",
                    message=f"Agent '{agent_name}' status was not changed to published"
                ).model_dump()

            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.SUCCESS,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            logger.info(f"Agent approved: {agent_name} ({organization})")

            return InternalResponse(
                success=True,
                message="Agent approval successful",
                data={
                    "agent_name": agent_name,
                    "organization": organization,
                    "status": DISCOVERABLE_STATUS
                }
            ).model_dump()
        except Exception as e:
            asyncio.run(audit_handle.handle({
                "operation_name": OperationName.APPROVE_AGENT,
                "level": LogLevel.MINOR,
                "result": OperationResult.FAILURE,
                "object_name": OperatorObject.AGENT,
                "details": details,
                "client_ip": "internal",
                "user_name": user_name
            }))
            logger.error(f"Failed to approve agent: {e}")
            return InternalResponse(
                success=False,
                error=str(e),
                message="Failed to update agent status"
            ).model_dump()