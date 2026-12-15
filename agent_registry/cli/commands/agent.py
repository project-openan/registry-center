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
"""
Agent Management Commands

Manage agent via internal UDS service.
"""

from argparse import ArgumentParser, Namespace
from typing import Dict

from agent_registry.cli import BaseCommand, CLI, Output
from agent_registry.cli.uds_client import get_uds_client


def format_timestamp(timestamp: str) -> str:
    """Format timestamp to seconds precision (YYYY-MM-DDTHH:MM:SS)"""
    if not timestamp or timestamp == 'N/A':
        return 'N/A'
    
    # Remove microseconds if present (e.g., 2026-05-07T08:11:36.193309 -> 2026-05-07T08:11:36)
    if '.' in timestamp:
        return timestamp.split('.')[0]
    
    # Remove trailing Z if present and add it back
    return timestamp.rstrip('Z')


@CLI.register
class AgentCommand(BaseCommand):
    """Agent management command group"""
    
    @property
    def name(self) -> str:
        return "agent"
    
    @property
    def help_text(self) -> str:
        return "Agent management commands via internal UDS service"
    
    @property
    def subcommands(self) -> Dict[str, BaseCommand]:
        return {
            "approval": ApprovalCommand(),
            "reject": RejectCommand(),
            "deprecate": DeprecateCommand(),
            "unpublish": UnpublishCommand(),
            "list": UDSListCommand(),
            "get": UDSGetCommand(),
            "set-tags": SetTagsCommand(),
        }
    
    def execute(self, args: Namespace) -> int:
        return 0


class UDSGetCommand(BaseCommand):
    """Get single agent metadata"""

    @property
    def name(self) -> str:
        return "get"

    @property
    def help_text(self) -> str:
        return "Get agent details (agentcard, status, tag)"

    @property
    def display_config(self) -> Dict:
        return {
            'table_fields': ['agent_name', 'organization', 'status', 'tags', 'created_at', 'updated_at'],
            'separate_fields': ['agentcard'],
            'field_labels': {
                'agent_name': 'Agent Name',
                'organization': 'Organization',
                'status': 'Status',
                'tags': 'Tags',
                'created_at': 'Created At',
                'updated_at': 'Updated At',
                'agentcard': 'Agent Card',
            }
        }

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--agent-name", "-n", required=True, help="Agent name")
        parser.add_argument("--org", "-o", required=True, help="Organization name")
        parser.add_argument("--format", "-f", choices=["text", "json", "table"], default="table")

    def execute(self, args: Namespace) -> int:
        output = Output(args.format)
        client = get_uds_client()

        result = client.get_agent(args.agent_name, args.org)

        if args.format == "json":
            output.print(result)
            return 0 if result.get("success") else 1

        if result.get("success"):
            data = result.get("data", {})
            
            flattened_data = {
                'agent_name': args.agent_name,
                'organization': args.org,
                'status': data.get('status', 'published'),
                'tags': ', '.join(data.get('tag', [])) or '',
                'created_at': format_timestamp(data.get('created_at', '')),
                'updated_at': format_timestamp(data.get('updated_at', '')),
                'agentcard': data.get('agentcard', {}),
            }
            
            print(self.format_output(flattened_data))
            return 0
        else:
            output.error(result.get("error", "Query failed"))
            if result.get("message"):
                print(f"  Message: {result['message']}")
            return 1


class UDSListCommand(BaseCommand):
    """List all agents metadata"""

    @property
    def name(self) -> str:
        return "list"

    @property
    def help_text(self) -> str:
        return "List all agents (agent_name, organization, status, tag)"

    @property
    def display_config(self) -> Dict:
        return {
            'table_fields': ['agent_name', 'organization', 'status', 'tags', 'created_at', 'updated_at'],
            'field_labels': {
                'agent_name': 'Agent Name',
                'organization': 'Organization',
                'status': 'Status',
                'tags': 'Tags',
                'created_at': 'Created At',
                'updated_at': 'Updated At',
            }
        }

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--format", "-f", choices=["text", "json", "table"], default="table")

    def execute(self, args: Namespace) -> int:
        output = Output(args.format)
        client = get_uds_client()

        result = client.list_agents()

        if args.format == "json":
            output.print(result)
            return 0 if result.get("success") else 1

        if result.get("success"):
            agents = result.get("data", {}).get("agents", [])
            if not agents:
                output.info("No agents found")
                return 0
            
            flattened_agents = []
            for agent in agents:
                flattened_agents.append({
                    'agent_name': agent.get("agent_name", "unknown"),
                    'organization': agent.get("organization", "unknown"),
                    'status': agent.get("status", "unknown"),
                    'tags': ', '.join(agent.get("tag", [])) or '',
                    'created_at': format_timestamp(agent.get("created_at", "")),
                    'updated_at': format_timestamp(agent.get("updated_at", "")),
                })
            
            print(self.format_list_output(flattened_agents, title=f"Agents List ({len(agents)} total)"))
            return 0
        else:
            output.error(result.get("error", "Query failed"))
            return 1


class ReviewActionCommand(BaseCommand):
    """A review action sent through the internal service.

    The remark is required wherever a review can start from, so every command
    takes one; it is recorded as the reason of the transition.
    """

    action: str = ''
    label: str = ''

    @property
    def name(self) -> str:
        return 'approval' if self.action == 'publish' else self.action

    @property
    def help_text(self) -> str:
        return f"{self.label} an agent (the remark is recorded as the reason)"

    @property
    def display_config(self) -> Dict:
        return {
            'table_fields': ['agent_name', 'organization', 'status'],
            'field_labels': {
                'agent_name': 'Agent Name',
                'organization': 'Organization',
                'status': 'Status',
            }
        }

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--agent-name", "-n", required=True, help="Agent name")
        parser.add_argument("--org", "-o", required=True, help="Organization name")
        parser.add_argument("--remark", "-r", required=True, help="Review reason, recorded with the action")
        parser.add_argument("--format", "-f", choices=["text", "json", "table"], default="table")

    def execute(self, args: Namespace) -> int:
        output = Output(args.format)
        client = get_uds_client()

        result = client.review_action(self.action, args.agent_name, args.org, args.remark)

        if args.format == "json":
            output.print(result)
            return 0 if result.get("success") else 1

        if result.get("success"):
            data = result.get("data", {})
            flattened_data = {
                'agent_name': args.agent_name,
                'organization': args.org,
                'status': data.get('status', ''),
            }
            print(self.format_output(flattened_data, title=f"{self.label} Result"))
            return 0
        else:
            output.error(result.get("error", f"{self.label} failed"))
            if result.get("message"):
                print(f"  Message: {result['message']}")
            return 1


class ApprovalCommand(ReviewActionCommand):
    """Approve a pending agent: registered -> published."""

    action = 'publish'
    label = 'Approval'


class RejectCommand(ReviewActionCommand):
    """Reject a pending agent: registered -> rejected."""

    action = 'reject'
    label = 'Rejection'


class DeprecateCommand(ReviewActionCommand):
    """Deprecate an agent; the status is terminal."""

    action = 'deprecate'
    label = 'Deprecation'


class UnpublishCommand(ReviewActionCommand):
    """Take a published agent back to pending review: published -> registered."""

    action = 'unpublish'
    label = 'Unpublish'


class SetTagsCommand(BaseCommand):
    """Set agent tags via UDS (full replacement)"""

    @property
    def name(self) -> str:
        return "set-tags"

    @property
    def help_text(self) -> str:
        return "Set agent tags (full replacement, not append)"

    @property
    def display_config(self) -> Dict:
        return {
            'table_fields': ['agent_name', 'organization', 'tags_set'],
            'field_labels': {
                'agent_name': 'Agent Name',
                'organization': 'Organization',
                'tags_set': 'Tags',
            }
        }

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--agent-name", "-n", required=True, help="Agent name")
        parser.add_argument("--org", "-o", required=True, help="Organization name")
        parser.add_argument("--tags", "-t", required=True, help="Tags (comma-separated, max 10)")
        parser.add_argument("--format", "-f", choices=["text", "json", "table"], default="table")

    def execute(self, args: Namespace) -> int:
        output = Output(args.format)
        client = get_uds_client()

        tags = [t.strip() for t in args.tags.split(",") if t.strip()]
        if not tags:
            output.error("No valid tags provided")
            return 1

        if len(tags) > 10:
            output.error(f"Tag limit exceeded: maximum 10 tags allowed, got {len(tags)}")
            return 1

        result = client.set_tags(args.agent_name, args.org, tags)

        if args.format == "json":
            output.print(result)
            return 0 if result.get("success") else 1

        if result.get("success"):
            data = result.get("data", {})
            
            flattened_data = {
                'agent_name': args.agent_name,
                'organization': args.org,
                'tags_set': ', '.join(tags),
            }
            
            print(self.format_output(flattened_data, title="Tags set successfully"))
            return 0
        else:
            output.error(result.get("error", "Set tags failed"))
            if result.get("message"):
                print(f"  Message: {result['message']}")
            return 1