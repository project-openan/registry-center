# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""ValidationResult human-readable rendering used by startup diagnostics."""

import pytest

from common.util.validation_result import ValidationResult

pytestmark = pytest.mark.unit


def test_str_includes_validity_and_message():
    assert str(ValidationResult(True, 'all good')) == 'True, msg: all good'
    assert str(ValidationResult(False, 'expired')) == 'False, msg: expired'
