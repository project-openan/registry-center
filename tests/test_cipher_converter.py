# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""CipherConverter: IANA cipher-suite strings to the OpenSSL colon format.

Known suites must map exactly through the table, TLS 1.3 names pass through,
unknown ``TLS_`` names are auto-converted structurally, and unparsable
entries are skipped instead of breaking the whole cipher string.
"""

import pytest

from agent_registry.cipher_converter import CipherConverter

pytestmark = pytest.mark.unit


class TestConvert:
    def test_known_suites_map_to_openssl_names(self):
        assert CipherConverter.convert(
            'TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384') == 'ECDHE-RSA-AES256-GCM-SHA384'
        assert CipherConverter.convert(
            'TLS_ECDHE_ECDSA_WITH_AES_128_GCM_SHA256') == 'ECDHE-ECDSA-AES128-GCM-SHA256'

    def test_tls13_suites_are_kept_as_is(self):
        iana = 'TLS_AES_256_GCM_SHA384,TLS_CHACHA20_POLY1305_SHA256'
        assert CipherConverter.convert(iana) == 'TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256'

    def test_multiple_entries_are_joined_with_colon(self):
        assert CipherConverter.convert(
            'TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256, TLS_DHE_RSA_WITH_AES_256_GCM_SHA384'
        ) == 'ECDHE-RSA-AES128-GCM-SHA256:DHE-RSA-AES256-GCM-SHA384'

    def test_unknown_tls_suite_is_auto_converted(self):
        assert CipherConverter.convert(
            'TLS_ECDHE_RSA_WITH_CHACHA20_POLY1305_SHA256'
        ) == 'ECDHE-RSA-CHACHA20-POLY1305-SHA256'

    def test_empty_entry_is_skipped_without_breaking_the_rest(self):
        assert CipherConverter.convert(
            'TLS_AES_128_GCM_SHA256,,TLS_AES_256_GCM_SHA384'
        ) == 'TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384'
        assert CipherConverter.convert(',') == ''


class TestAutoConvert:
    def test_strips_tls_prefix_and_converts_underscores(self):
        assert CipherConverter._auto_convert('TLS_RSA_WITH_AES_128_CBC_SHA') == 'RSA-AES-128-CBC-SHA'
        assert CipherConverter._auto_convert('FOO_BAR_BAZ') == 'FOO-BAR-BAZ'

    def test_non_string_entry_fails_soft_to_empty(self):
        # Defensive: convert() only feeds strings; a wrong type must be
        # swallowed to '' so one bad entry cannot abort the whole conversion.
        assert CipherConverter._auto_convert(None) == ''
