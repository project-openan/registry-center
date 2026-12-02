# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Behavior tests for the static-token digest CLI.

The tool reads the HMAC key from an environment variable and the token from
the terminal (getpass), so no secret ever reaches disk or argv. It must fail
closed with a clear message on stderr when either input is missing, and print
exactly the token fingerprint on success.
"""

import pytest

from agent_registry.integration import token_digest
from agent_registry.integration.authn import token_fingerprint

pytestmark = pytest.mark.unit

DEFAULT_KEY_ENV = 'INTEGRATION_TOKEN_HMAC_KEY'


class TestTokenDigestMain:
    def test_missing_key_env_reports_and_exits_1(self, monkeypatch, capsys):
        monkeypatch.delenv(DEFAULT_KEY_ENV, raising=False)
        assert token_digest.main([]) == 1
        assert DEFAULT_KEY_ENV in capsys.readouterr().err

    def test_custom_key_env_name_is_honoured(self, monkeypatch, capsys):
        monkeypatch.delenv('OTHER_HMAC_KEY', raising=False)
        assert token_digest.main(['--key-env', 'OTHER_HMAC_KEY']) == 1
        assert 'OTHER_HMAC_KEY' in capsys.readouterr().err

    def test_empty_token_is_rejected(self, monkeypatch, capsys):
        monkeypatch.setenv(DEFAULT_KEY_ENV, 'unit-key')
        monkeypatch.setattr('agent_registry.integration.token_digest.getpass.getpass',
                            lambda prompt='': '')
        assert token_digest.main([]) == 1
        assert 'Token must not be empty' in capsys.readouterr().err

    def test_valid_token_prints_hmac_fingerprint(self, monkeypatch, capsys):
        monkeypatch.setenv(DEFAULT_KEY_ENV, 'unit-key')
        monkeypatch.setattr('agent_registry.integration.token_digest.getpass.getpass',
                            lambda prompt='': 'secret-token')
        assert token_digest.main([]) == 0
        out = capsys.readouterr().out.strip()
        # stdout must carry the digest, never the token itself
        assert out == token_fingerprint('secret-token', 'unit-key')
        assert 'secret-token' not in out
