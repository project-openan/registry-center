# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""JWKProvider: certificate-backed JWKS for the /jwks endpoint.

The provider must derive ``kid`` from the certificate serial number, publish
RSA/EC public keys as verification JWKs, cache the loaded set, and fail with
CertLoadError (never a raw crypto exception) for unusable certificates.
"""

import datetime

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import dsa, ec, rsa
from cryptography.x509.oid import NameOID

from agent_registry.agent_registry.jwk_provider import CertLoadError, JWKProvider
from test_integration_cert_auth import _make_cert, _write_cert

pytestmark = pytest.mark.unit


def _cert(tmp_path, key, curve_name=None):
    cert = _make_cert(
        'backend-agent', key, None, None,
        datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1))
    path = tmp_path / f'backend_{curve_name or "rsa"}.cer'
    _write_cert(path, cert)
    return path, cert


class TestRsaJwk:
    @pytest.fixture
    def provider(self, tmp_path):
        path, cert = _cert(tmp_path, rsa.generate_private_key(public_exponent=65537, key_size=2048))
        return JWKProvider(str(path)), cert

    def test_get_jwk_set_builds_rsa_verification_jwk(self, provider):
        jwk_provider, cert = provider
        jwks = jwk_provider.get_jwk_set()
        assert len(jwks) == 1
        jwk = jwks[0]
        assert jwk.key_type == 'RSA'
        assert jwk.key_id == format(cert.serial_number, 'x')
        assert isinstance(jwk.key, rsa.RSAPublicKey)
        assert jwk.key.public_numbers() == \
            cert.public_key().public_numbers()

    def test_jwk_set_is_cached(self, provider, tmp_path):
        jwk_provider, _ = provider
        first = jwk_provider.get_jwk_set()
        # delete the certificate: a later call must serve the cached set
        (tmp_path / 'backend_rsa.cer').unlink()
        assert jwk_provider.get_jwk_set() is first

    def test_get_public_key_pem_returns_subject_public_key_info(self, provider):
        jwk_provider, cert = provider
        expected = cert.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo)
        assert jwk_provider.get_public_key_pem() == expected


class TestEcJwk:
    def test_ec_certificate_publishes_es256_jwk(self, tmp_path):
        # Regression: _public_key_to_jwk_dict used to dispatch on
        # __class__.__name__ == 'EllipticCurvePublicKey', but cryptography 50
        # names the concrete EC instance 'ECPublicKey', so valid EC
        # certificates were rejected as an unsupported key type. Dispatch by
        # isinstance instead; the EC branch must publish an ES256 JWK.
        path, cert = _cert(tmp_path, ec.generate_private_key(ec.SECP256R1()), 'p256')
        jwks = JWKProvider(str(path)).get_jwk_set()
        assert len(jwks) == 1
        jwk = jwks[0]
        assert jwk.key_type == 'EC'
        assert jwk.key_id == format(cert.serial_number, 'x')
        assert jwk.key.curve.name == 'secp256r1'
        assert isinstance(jwk.key, ec.EllipticCurvePublicKey)
        assert jwk.key.public_numbers() == cert.public_key().public_numbers()


class TestUnsupportedAndBrokenCerts:
    def test_dsa_key_type_is_rejected(self, tmp_path):
        path, _ = _cert(tmp_path, dsa.generate_private_key(key_size=2048), 'dsa')
        with pytest.raises(CertLoadError, match='Unsupported key type'):
            JWKProvider(str(path)).get_jwk_set()

    def test_missing_certificate_file_raises_cert_load_error(self, tmp_path):
        with pytest.raises(CertLoadError, match='Failed to load certificate'):
            JWKProvider(str(tmp_path / 'absent.cer')).get_jwk_set()

    def test_public_key_pem_missing_file_raises_cert_load_error(self, tmp_path):
        with pytest.raises(CertLoadError, match='Failed to load public key'):
            JWKProvider(str(tmp_path / 'absent.cer')).get_public_key_pem()

    def test_garbage_certificate_raises_cert_load_error(self, tmp_path):
        bad = tmp_path / 'garbage.cer'
        bad.write_text('not a certificate', encoding='utf-8')
        with pytest.raises(CertLoadError, match='Failed to load certificate'):
            JWKProvider(str(bad)).get_jwk_set()
