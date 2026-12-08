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

import re
import threading
from typing import Optional

from a2a.types import AgentCard, AgentProvider, AgentSkill, AgentCapabilities, AgentInterface
from fastapi import HTTPException, status
from google.protobuf.internal.containers import RepeatedScalarFieldContainer, RepeatedCompositeFieldContainer
from google.protobuf.json_format import MessageToJson
from loguru import logger
from pydantic import HttpUrl

from .blacklist_config import (
    PROMPT_INJECTION_BLACKLIST_ALL,
    DANGEROUS_SKILL_BLACKLIST_ALL,
    MASTER_BLACKLIST_ALL
)
from agent_registry.status import is_known_status

_NAME_PATTERN = re.compile(r'^[a-zA-Z0-9_-]+(?:\s+[a-zA-Z0-9_-]+)*$')

NAME_MAX_LENGTH = 100
ORGANIZATION_MAX_LENGTH = 100
DESCRIPTION_MAX_LENGTH = 1000
URL_MAX_LENGTH = 1024
VERSION_MAX_LENGTH = 50
INPUT_OUTPUT_MAX_LENGTH = 100
MAX_NUMBER_OF_SKILLS = 100
SKILL_MAX_LENGTH = 4096
MAX_NUMBER_OF_AGENT_EXTENSION = 10
AGENT_EXTENSION_MAX_LENGTH = 512

_DANGEROUS_CHARS = re.compile(r'[\x00-\x1F\x7F\x80-\x9F\u2028\u2029\u202D\u202E\u200B\u200C\u200D\uFEFF\u2066-\u2069]')


def check_blacklist(text: str, blacklist: list, field_name: str):
    text_lower = text.lower()
    for pattern in blacklist:
        if pattern.lower() in text_lower:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'{field_name} contains prohibited content.')


def validate_name(v: str):
    if len(v) > NAME_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f'The agent name can contain a maximum of {NAME_MAX_LENGTH} characters.')
    if not _NAME_PATTERN.fullmatch(v):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='The name can contain only letters, digits, hyphens (-), underscores (_), spaces.')
    check_blacklist(v, MASTER_BLACKLIST_ALL, "name")


def validate_description(description: str):
    if len(description) > DESCRIPTION_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f'The agent description can contain a maximum of {DESCRIPTION_MAX_LENGTH} characters.')
    if _DANGEROUS_CHARS.search(description):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='Agent description contains invalid or dangerous characters.')
    check_blacklist(description, PROMPT_INJECTION_BLACKLIST_ALL, "description")
    check_blacklist(description, DANGEROUS_SKILL_BLACKLIST_ALL, "description")


def validate_supported_interfaces(supported_interfaces: RepeatedCompositeFieldContainer[AgentInterface]):
    for interface in supported_interfaces:
        if len(interface.url) > URL_MAX_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'The agent url can contain a maximum of {URL_MAX_LENGTH} characters.')
        try:
            HttpUrl(interface.url)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail='Provider URL must be a valid web URL.') from e


def validate_version(version: str):
    if len(version) > VERSION_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f'The agent version can contain a maximum of {VERSION_MAX_LENGTH} characters.')


def validate_default_input_modes(default_input_modes: RepeatedScalarFieldContainer[str]):
    if len(default_input_modes) > INPUT_OUTPUT_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f'The agent default_input_modes can contain a maximum of {INPUT_OUTPUT_MAX_LENGTH} params.')
    for mode in default_input_modes:
        if len(mode) > INPUT_OUTPUT_MAX_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'Each default_input_mode must not exceed {INPUT_OUTPUT_MAX_LENGTH} characters.')
        if _DANGEROUS_CHARS.search(mode):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail='default_input_mode contains invalid or dangerous characters.')


def validate_default_output_modes(default_output_modes: RepeatedScalarFieldContainer[str]):
    if len(default_output_modes) > INPUT_OUTPUT_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f'The agent default_output_modes can contain a maximum of {INPUT_OUTPUT_MAX_LENGTH} params.')
    for mode in default_output_modes:
        if len(mode) > INPUT_OUTPUT_MAX_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'Each default_output_mode must not exceed {INPUT_OUTPUT_MAX_LENGTH} characters.')
        if _DANGEROUS_CHARS.search(mode):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail='default_output_mode contains invalid or dangerous characters.')


def validate_skills(skills: RepeatedCompositeFieldContainer[AgentSkill]):
    if len(skills) > MAX_NUMBER_OF_SKILLS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f'The agent can contain a maximum of {MAX_NUMBER_OF_SKILLS} skills')
    
    for skill in skills:
        check_blacklist(skill.name, MASTER_BLACKLIST_ALL, "skill name")
        check_blacklist(skill.description, MASTER_BLACKLIST_ALL, "skill description")
        for tag in skill.tags:
            check_blacklist(tag, MASTER_BLACKLIST_ALL, "skill tag")
        skill_json = MessageToJson(skill)
        if len(skill_json) > SKILL_MAX_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'Skill JSON length exceeds the maximum allowed length of {SKILL_MAX_LENGTH}')


def validate_capabilities(capabilities: AgentCapabilities):
    if capabilities.extensions is not None:
        if len(capabilities.extensions) > MAX_NUMBER_OF_AGENT_EXTENSION:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'The number of supported protocol extensions of the agent can not exceed'
                       f' {MAX_NUMBER_OF_AGENT_EXTENSION}.')
        for extension in capabilities.extensions:
            extension_json = MessageToJson(extension)
            if len(extension_json) > AGENT_EXTENSION_MAX_LENGTH:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f'Agent extension JSON length exceeds the maximum allowed length of'
                           f' {AGENT_EXTENSION_MAX_LENGTH}')


def validate_provider(provider: AgentProvider):
    # 1. Provider must exist
    if not provider:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='Agent provider is required.')

    # 2. Organization must exist and be non-empty
    org = getattr(provider, 'organization', None)
    if org is None or not org.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='Agent provider organization is required and cannot be empty.')
    if "/" in org or "\\" in org or org in {".", ".."}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='Agent provider organization must be a single URL path segment.')

    # 3. Length limit
    if len(org) > ORGANIZATION_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f'The agent organization can contain a maximum of {ORGANIZATION_MAX_LENGTH} characters.')

    # 4. Dangerous character check
    if _DANGEROUS_CHARS.search(org):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='Agent provider organization contains invalid or dangerous characters.')

    # 5. URL validation
    url = getattr(provider, 'url', None)
    if url:
        if len(url) > URL_MAX_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"The URL for the agent provider's website or relevant documentation can contain "
                       f"a maximum of {URL_MAX_LENGTH} characters.")
        try:
            HttpUrl(url)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail='Provider URL must be a valid web URL.') from e


def incomplete_card_reason(agent: AgentCard) -> Optional[str]:
    """Why consumers cannot dispatch to this card, or None when it is complete.

    Consumers such as the workflow-engine SDK reject a card without
    capabilities or supported interfaces, and skip an interface without a
    protocol binding (#105). protocolVersion stays optional. Each interface's
    url is already checked by validate_supported_interfaces.
    """
    # A parsed protobuf message always has a capabilities object; HasField
    # tells whether the request actually sent one.
    if not agent.HasField("capabilities"):
        return 'Agent capabilities are required.'
    if not agent.supported_interfaces:
        return 'At least one supported interface is required.'
    if any(not interface.protocol_binding.strip() for interface in agent.supported_interfaces):
        return 'Each supported interface requires a protocolBinding.'
    return None


# (organization, name) of incomplete cards already reported, so a frequent
# poller does not repeat the warning on every read (#105).
_hidden_incomplete_reported: set = set()
_hidden_incomplete_reported_lock = threading.Lock()


def is_hidden_as_incomplete(agent: AgentCard) -> bool:
    """True for a card consumers cannot dispatch to, which discovery hides.

    Registration, update and publish refuse such cards (#105), but cards stored
    before that check may still be published. Every discovery path, including
    the semantic-selection candidates, hides them through this function, so a
    hidden card is reported whichever path hides it first. The management list
    keeps them so an operator can repair one with PUT or remove it with DELETE.
    Each card is logged once per process.
    """
    reason = incomplete_card_reason(agent)
    if reason is None:
        return False
    key = (agent.provider.organization, agent.name)
    with _hidden_incomplete_reported_lock:
        first_report = key not in _hidden_incomplete_reported
        _hidden_incomplete_reported.add(key)
    if first_report:
        logger.warning(f"Hiding incomplete agent card from discovery: name={agent.name}, "
                       f"org={agent.provider.organization}: {reason} "
                       f"Update it with PUT or remove it with DELETE.")
    return True


def validate_required_fields(agent: AgentCard):
    reason = incomplete_card_reason(agent)
    if reason is not None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=reason)


def validate_agent_card(agent: AgentCard):
    """Validate AgentCard data (excluding status field)"""
    validate_name(agent.name)
    validate_description(agent.description)
    validate_version(agent.version)
    validate_default_input_modes(agent.default_input_modes)
    validate_default_output_modes(agent.default_output_modes)
    validate_skills(agent.skills)
    validate_capabilities(agent.capabilities)
    validate_provider(agent.provider)
    validate_supported_interfaces(agent.supported_interfaces)
    validate_required_fields(agent)


def validate_status(value: str):
    """Validate status field value (for agentregistry.json)"""
    if not is_known_status(value):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='Agent status must be one of "registered", "published", "rejected", "deprecated"')
