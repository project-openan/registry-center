# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""StoragePath contract for backend public-key files.

JWKS files live under ``etc/sign_verify/jwks`` keyed by organization/agent or
by an agent-name+URL hash; every caller-supplied path fragment must be
traversal-checked, and files/directories carry restrictive permissions.
"""

import hashlib
import os

import pytest

from agent_registry.signature.storage import StoragePath

pytestmark = pytest.mark.unit


class TestGetStoragePath:
    def test_organization_layout(self):
        path = StoragePath.get_storage_path('OrgA', 'agent-1')
        assert path.endswith(os.path.join('OrgA', 'agent-1.json'))
        assert 'jwks' in path

    def test_path_traversal_via_organization_is_rejected(self):
        with pytest.raises(ValueError, match='Path traversal'):
            StoragePath.get_storage_path('../escape', 'agent-1')

    def test_path_traversal_via_agent_name_is_rejected(self):
        # forward slashes keep the traversal meaningful on every platform: a
        # backslash is a legal filename character on Linux, where realpath
        # correctly keeps such a name inside the jwks directory
        with pytest.raises(ValueError, match='Path traversal'):
            StoragePath.get_storage_path('OrgA', '../../escape')

    def test_without_organization_provider_url_is_required(self):
        with pytest.raises(ValueError, match='provider_url is required'):
            StoragePath.get_storage_path(None, 'agent-1', provider_url=None)

    def test_without_organization_uses_sha256_of_name_and_url(self):
        digest = hashlib.sha256('agent-1https://p.example'.encode('utf-8')).hexdigest()
        path = StoragePath.get_storage_path(None, 'agent-1', 'https://p.example')
        assert os.path.basename(path) == f'{digest}.json'
        # the provider URL is hashed, never path-joined, so arbitrary bytes
        # (including separators) cannot escape the jwks directory
        weird = StoragePath.get_storage_path(None, 'agent-1', '..\\..\\escape')
        assert os.path.basename(weird).endswith('.json')


class TestOrganizationDir:
    def test_returns_directory_under_base(self):
        assert StoragePath.get_organization_dir('OrgA').endswith('OrgA')

    def test_traversal_is_rejected(self):
        with pytest.raises(ValueError, match='Path traversal'):
            StoragePath.get_organization_dir('../../escape')


class TestFileHelpers:
    def test_ensure_directory_exists_creates_parents(self, tmp_path):
        target = tmp_path / 'deep' / 'nested' / 'key.json'
        StoragePath.ensure_directory_exists(str(target))
        assert target.parent.is_dir()

    def test_set_file_permissions_on_existing_file(self, tmp_path):
        key = tmp_path / 'key.json'
        key.write_text('{}', encoding='utf-8')
        StoragePath.set_file_permissions(str(key))  # must not raise

    def test_set_file_permissions_ignores_missing_file(self, tmp_path):
        StoragePath.set_file_permissions(str(tmp_path / 'absent.json'))  # no-op

    def test_is_valid_path_true_for_real_file(self, tmp_path):
        key = tmp_path / 'key.json'
        key.write_text('{}', encoding='utf-8')
        assert StoragePath.is_valid_path(str(key)) is True

    def test_is_valid_path_false_for_directory(self, tmp_path):
        assert StoragePath.is_valid_path(str(tmp_path)) is False

    def test_is_valid_path_false_for_missing_file(self, tmp_path):
        assert StoragePath.is_valid_path(str(tmp_path / 'absent.json')) is False

    def test_is_valid_path_false_for_unusable_input(self):
        # Defensive: any constructor/stat error degrades to False, never raises
        assert StoragePath.is_valid_path(None) is False
