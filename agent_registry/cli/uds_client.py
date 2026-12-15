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
CLI UDS Client

Unified socket client for CLI commands to communicate with internal UDS service.
All CLI commands that need internal service access should use this client.

Note: UDS (Unix Domain Socket) is only supported on Linux. Windows is not supported.
"""

import json
import socket
import getpass
from typing import Dict, Any, Optional, List

from loguru import logger

from agent_registry.config import IS_WINDOWS


class UDSClient:
    """
    UDS Socket Client for CLI

    Communicates with internal service via Unix Domain Socket.
    All CLI commands should use this client for internal operations.
    
    Note: Only works on Linux. Windows environment will return errors.
    """

    SOCKET_PATH = "run/registry-center/internal.sock"

    def __init__(self, socket_path: str = None):
        self.socket_path = socket_path or self.SOCKET_PATH
        self.is_windows = IS_WINDOWS

    def send_request(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send request to internal UDS service

        Args:
            action: Action type (e.g., "approval")
            params: Request parameters

        Returns:
            Response dict with success, error, message, data fields
        """
        if self.is_windows:
            logger.error("Registry center startup failed: Windows environment is not supported. Please run in a Linux environment.")
            return {
                "success": False,
                "error": "Platform not supported",
                "message": "Registry center startup failed: Windows environment is not supported. Please run in a Linux environment."
            }
        
        request = {
            "action": action,
            "params": params
        }

        client_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client_socket.settimeout(10)
        connect_error = None
        try:
            client_socket.connect(self.socket_path)
        except FileNotFoundError:
            connect_error = {
                "success": False,
                "error": "Socket not found",
                "message": f"Internal service is not running (socket: {self.socket_path})"
            }
        except PermissionError:
            connect_error = {
                "success": False,
                "error": "Permission denied",
                "message": "You don't have permission to access registry center"
            }
        except ConnectionRefusedError:
            connect_error = {
                "success": False,
                "error": "Connection refused",
                "message": "Internal service is not accepting connections"
            }
        except OSError as e:
            connect_error = {
                "success": False,
                "error": "Connection failed",
                "message": str(e)
            }

        # Close on every connect failure: the socket is only handed to the
        # finally block below once the connection succeeded.
        if connect_error is not None:
            client_socket.close()
            return connect_error

        try:
            client_socket.sendall(json.dumps(request).encode('utf-8'))

            response_chunks = []
            while True:
                chunk = client_socket.recv(4096)
                if not chunk:
                    break
                response_chunks.append(chunk)
                try:
                    json.loads(b''.join(response_chunks).decode('utf-8'))
                    break
                except json.JSONDecodeError:
                    continue
            response = b''.join(response_chunks)
            result = json.loads(response.decode('utf-8'))

            return result
        except json.JSONDecodeError as e:
            logger.error(f"Invalid response from server: {e}")
            return {
                "success": False,
                "error": "Invalid response",
                "message": str(e)
            }
        except Exception as e:
            logger.error(f"Error communicating with server: {e}")
            return {
                "success": False,
                "error": "Communication error",
                "message": str(e)
            }
        finally:
            client_socket.close()

    def review_action(self, action: str, agent_name: str, organization: str, remark: str,
                      user_name: Optional[str] = None) -> Dict[str, Any]:
        """Send a review action.

        Args:
            action: publish, reject, deprecate or unpublish
            agent_name: Agent name
            organization: Organization name
            remark: Review reason; the service refuses an empty one
            user_name: Operator recorded with the action; defaults to the login running the CLI
        """
        return self.send_request('approval' if action == 'publish' else action, {
            "agent_name": agent_name,
            "organization": organization,
            "remark": remark,
            "user_name": user_name or getpass.getuser(),
        })

    def approval_agent(self, agent_name: str, organization: str, remark: str,
                       user_name: Optional[str] = None) -> Dict[str, Any]:
        """Approve a registered agent (review action ``publish``)."""
        return self.review_action("publish", agent_name, organization, remark, user_name)

    def get_agent(self, agent_name: str, organization: str) -> Dict[str, Any]:
        """Get single agent metadata (agent_name, organization, status, tag)"""
        return self.send_request("get_agent", {
            "agent_name": agent_name,
            "organization": organization
        })

    def list_agents(self) -> Dict[str, Any]:
        """Get all agents metadata"""
        return self.send_request("list_agents", {})

    def set_tags(self, agent_name: str, organization: str, tags: List[str]) -> Dict[str, Any]:
        """Set agent tags (full replacement)"""
        return self.send_request("set_tag", {
            "agent_name": agent_name,
            "organization": organization,
            "tags": tags
        })

    # Tag entity management methods
    def create_tag(self, name: str) -> Dict[str, Any]:
        """Create a new tag entity"""
        return self.send_request("create_tag", {"name": name})

    def get_tag(self, tag_id: str = None, name: str = None) -> Dict[str, Any]:
        """Get tag by tag_id or name"""
        params = {}
        if tag_id:
            params["tag_id"] = tag_id
        elif name:
            params["name"] = name
        return self.send_request("get_tag", params)

    def update_tag(self, tag_id: str, new_name: str) -> Dict[str, Any]:
        """Update tag name"""
        return self.send_request("update_tag", {
            "tag_id": tag_id,
            "name": new_name
        })

    def delete_tag(self, tag_id: str) -> Dict[str, Any]:
        """Delete a tag"""
        return self.send_request("delete_tag", {"tag_id": tag_id})

    def list_tags(self) -> Dict[str, Any]:
        """List all tags"""
        return self.send_request("list_tags", {})

_client: Optional[UDSClient] = None


def get_uds_client() -> UDSClient:
    """Get global UDS client instance"""
    global _client
    if _client is None:
        _client = UDSClient()
        if IS_WINDOWS:
            logger.error("Registry center startup failed: Windows environment is not supported. Please run in a Linux environment.")
    return _client