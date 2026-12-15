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

from agent_registry.internal.handlers.base_handler import BaseUDSHandler
from agent_registry.internal.handlers.review_handler import (
    ApprovalHandler, DeprecateHandler, RejectHandler, UnpublishHandler
)
from agent_registry.internal.handlers.set_tags_handler import SetTagsHandler
from agent_registry.internal.handlers.tag_handler import (
    TagCreateHandler, TagGetHandler, TagUpdateHandler, TagDeleteHandler, TagListHandler
)

__all__ = [
    'BaseUDSHandler',
    'ApprovalHandler',
    'RejectHandler', 'DeprecateHandler', 'UnpublishHandler',
    'SetTagsHandler',
    'TagCreateHandler', 'TagDeleteHandler', 'TagUpdateHandler',
    'TagGetHandler', 'TagListHandler',
]