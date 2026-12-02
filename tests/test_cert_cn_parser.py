# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""Certificate subject CN extraction and CN format validation.

The parser is the identity anchor for owner attribution: a subject without a
CN must yield nothing (never a guessed value), and ``validate_cn`` is the
strict gate that rejects spaces, underscores and oversized names.
"""

import pytest

from common.cert.cert_cn_parser import (
    extract_cn_from_cert,
    extract_cn_from_subject,
    validate_cn,
)
from common.cert.x509_obj import CertObj

pytestmark = pytest.mark.unit


class TestExtractCnFromSubject:
    def test_returns_cn_value_from_rfc4514_subject(self):
        assert extract_cn_from_subject('CN=agent-admin-001,OU=ops,O=corp') == 'agent-admin-001'

    def test_rfc4514_escaped_comma_is_honored_inside_cn(self):
        # Regression: `CN=([^,]+)` used to stop at the comma of the RFC4514
        # escape `\,` and truncate the CN to `agent\`; the later `\,`->`,`
        # restore never found its pattern. The regex must treat `\,` as an
        # escaped literal comma and restore it after extraction.
        assert extract_cn_from_subject(r'CN=agent\,x,OU=ops') == 'agent,x'

    def test_cn_without_comma_is_returned_verbatim(self):
        assert extract_cn_from_subject('CN=plain') == 'plain'

    def test_subject_without_cn_returns_none(self):
        assert extract_cn_from_subject('OU=ops,O=corp') is None

    def test_empty_subject_returns_none(self):
        assert extract_cn_from_subject('') is None


def test_extract_cn_from_cert_delegates_to_subject():
    cert = CertObj.from_dict({'subject': 'CN=cert-cn,OU=ops'})
    assert extract_cn_from_cert(cert) == 'cert-cn'


class TestValidateCn:
    @pytest.mark.parametrize('cn', ['a', 'agent-001', 'A.b-c', 'a' * 64])
    def test_accepts_letters_digits_hyphen_dot_within_64_bytes(self, cn):
        assert validate_cn(cn) is True

    def test_rejects_empty_value(self):
        assert validate_cn('') is False

    def test_rejects_names_longer_than_64_utf8_bytes(self):
        assert validate_cn('a' * 65) is False

    @pytest.mark.parametrize('cn', ['bad_cn', 'has space', 'cn!', 'name/name'])
    def test_rejects_forbidden_characters(self, cn):
        assert validate_cn(cn) is False
