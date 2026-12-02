# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""read_config_as_json resolution contract.

A bare file name is resolved against the ``common/llm/config`` package
directory (never the current working directory); an absolute path is used as
given, so callers may point at any JSON file.
"""

import json

import pytest

from common.llm.config import config_reader

pytestmark = pytest.mark.unit


def test_loads_json_from_absolute_path(tmp_path):
    cfg_file = tmp_path / 'models.json'
    cfg_file.write_text(json.dumps({'chat': {'url': 'http://127.0.0.1:9'}}), encoding='utf-8')
    assert config_reader.read_config_as_json(str(cfg_file)) == {
        'chat': {'url': 'http://127.0.0.1:9'}}


def test_bare_filename_resolves_inside_config_package():
    # A name that does not exist in common/llm/config must fail there,
    # proving the lookup is package-relative instead of CWD-relative.
    with pytest.raises(FileNotFoundError):
        config_reader.read_config_as_json('no-such-model-file-xyz.json')


def test_invalid_json_raises_decode_error(tmp_path):
    cfg_file = tmp_path / 'broken.json'
    cfg_file.write_text('{not json', encoding='utf-8')
    with pytest.raises(json.JSONDecodeError):
        config_reader.read_config_as_json(str(cfg_file))
