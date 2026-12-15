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
from enum import Enum


class Action(str, Enum):
    APPROVAL = "approval"
    REJECT = "reject"
    DEPRECATE = "deprecate"
    UNPUBLISH = "unpublish"
    GET_AGENT = "get_agent"
    LIST_AGENTS = "list_agents"
    
    SET_TAG = "set_tag"
    
    CREATE_TAG = "create_tag"
    GET_TAG = "get_tag"
    UPDATE_TAG = "update_tag"
    DELETE_TAG = "delete_tag"
    LIST_TAGS = "list_tags"