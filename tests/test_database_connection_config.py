# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Shared connection-source contract; fixtures never use operator credentials."""
import dataclasses
import json
import os
from pathlib import Path

import pytest

from common.util.database_config import DatabaseConfigError, DatabaseProfile, load_profile

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    monkeypatch.setattr(os, "environ", {})


@pytest.fixture
def profile():
    return DatabaseProfile(
        {"host": "default", "port": 3306, "pool_min": 1, "pool_max": 20},
        {"host": ("MYSQL_HOST", "DB_HOST"), "user": ("MYSQL_USER",)},
        {"password": ("MYSQL_PASSWORD", "DB_PASSWORD")},
        ("user", "password"), {"port": (1, 65535), "pool_min": (0, 100), "pool_max": (1, 100)})


def write_config(root, value, name="mysql"):
    path = root / "etc/conf/db" / (name + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_precedence_across_aliases(tmp_path, monkeypatch, profile):
    write_config(tmp_path, {"host": "file", "user": "file", "password_env": "CUSTOM_SECRET"})
    (tmp_path / ".env").write_text("MYSQL_HOST=dotenv\nCUSTOM_SECRET=dotenv\n")
    monkeypatch.setenv("DB_HOST", "process")
    monkeypatch.setenv("CUSTOM_SECRET", "process-secret")
    result = load_profile("mysql", profile, tmp_path)
    assert result["host"] == "process" and result["password"] == "process-secret"
    assert "password_env" not in result


def test_environment_only_no_files_written(tmp_path, monkeypatch, profile):
    monkeypatch.setenv("MYSQL_USER", "fixture")
    monkeypatch.setenv("MYSQL_PASSWORD", "")
    assert load_profile("mysql", profile, tmp_path)["password"] == ""
    assert not list(tmp_path.iterdir())


def test_custom_secret_cannot_use_other_role_password(tmp_path, monkeypatch, profile):
    write_config(tmp_path, {"user": "fixture", "password_env": "AUDIT_SECRET"})
    monkeypatch.setenv("DB_PASSWORD", "primary-secret")
    with pytest.raises(DatabaseConfigError, match="AUDIT_SECRET is not set"):
        load_profile("mysql", profile, tmp_path)


@pytest.mark.parametrize("config", [
    {"password": "do-not-print"}, {"unknown": "do-not-print"}, {"port": "do-not-print"},
    {"port": 0}, {"port": True}, {"pool_min": 30}, {"password_env": "do-not-print!"},
])
def test_invalid_config_does_not_disclose_values(tmp_path, monkeypatch, profile, config):
    write_config(tmp_path, {"user": "fixture", **config})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    with pytest.raises(DatabaseConfigError) as error:
        load_profile("mysql", profile, tmp_path)
    assert "do-not-print" not in str(error.value)


def test_selected_profile_only(tmp_path, monkeypatch, profile):
    write_config(tmp_path, {"user": "fixture"})
    write_config(tmp_path, {"password": "invalid-inactive"}, "postgresql")
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    assert load_profile("mysql", profile, tmp_path)["user"] == "fixture"


def test_external_directory_and_dotenv_literal_secret(tmp_path, monkeypatch, profile):
    path = tmp_path / "external"
    path.mkdir()
    (path / "mysql.json").write_text('{"user":"fixture"}')
    (tmp_path / ".env").write_text('DATABASE_CONFIG_DIR=external\nMYSQL_PASSWORD="literal$' + '{OTHER}"\n')
    result = load_profile("mysql", profile, tmp_path)
    assert result["password"] == "literal$" + "{OTHER}"


@pytest.mark.parametrize("content", ['[]', '{invalid', '{"user":"a","user":"b"}'])
def test_malformed_and_duplicate_json(tmp_path, profile, content):
    path = write_config(tmp_path, {})
    path.write_text(content)
    with pytest.raises(DatabaseConfigError):
        load_profile("mysql", profile, tmp_path)


def test_absent_profile_uses_built_in_defaults(tmp_path, monkeypatch, profile):
    monkeypatch.setenv("MYSQL_USER", "fixture")
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    assert load_profile("mysql", profile, tmp_path)["host"] == "default"
    assert not (tmp_path / "etc/conf/db").exists()


def test_absent_profile_without_a_required_field_is_reported(tmp_path, monkeypatch, profile):
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    with pytest.raises(DatabaseConfigError, match="configure user"):
        load_profile("mysql", profile, tmp_path)


def test_all_templates_are_secret_free_and_runtime_profiles_ignored():
    root = Path(__file__).resolve().parents[1]
    for path in (root / "etc/conf/db").glob("*.template"):
        config = json.loads(path.read_text())
        assert "password" not in config and "token" not in config
    for filename in (".gitignore", ".dockerignore", ".gcloudignore"):
        assert "etc/conf/db/*.json" in (root / filename).read_text().splitlines()


def _profile_with(defaults, **extra):
    """Profile whose user/password come from env; extra knobs ride in defaults."""
    base = DatabaseProfile(
        defaults,
        {"user": ("MYSQL_USER",)},
        {"password": ("MYSQL_PASSWORD",)},
        ("user", "password"))
    return dataclasses.replace(base, **extra)


def test_integer_field_may_be_absent(tmp_path, monkeypatch):
    # An optional integer knob missing from the config is skipped, not an error.
    profile = _profile_with({"host": "default"}, integers={"port": (1, 65535)})
    monkeypatch.setenv("MYSQL_USER", "fixture")
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    result = load_profile("mysql", profile, tmp_path)
    assert result["host"] == "default" and "port" not in result


def test_path_field_must_be_a_string(tmp_path, monkeypatch):
    profile = _profile_with({"socket": ""}, paths=("socket",))
    write_config(tmp_path, {"user": "fixture", "socket": 123})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    with pytest.raises(DatabaseConfigError, match="invalid socket"):
        load_profile("mysql", profile, tmp_path)


def test_relative_path_field_is_resolved_against_root(tmp_path, monkeypatch):
    profile = _profile_with({"socket": ""}, paths=("socket",))
    write_config(tmp_path, {"user": "fixture", "socket": "run/mysql.sock"})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    result = load_profile("mysql", profile, tmp_path)
    assert result["socket"] == str(tmp_path / "run" / "mysql.sock")


def test_uri_with_embedded_credentials_is_rejected(tmp_path, monkeypatch):
    profile = _profile_with({"uri": ""})
    write_config(tmp_path, {"user": "fixture", "uri": "postgresql://user:pw@localhost/db"})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    with pytest.raises(DatabaseConfigError, match="credentials in uri are not allowed"):
        load_profile("mysql", profile, tmp_path)


def test_malformed_uri_is_rejected(tmp_path, monkeypatch):
    profile = _profile_with({"uri": ""})
    write_config(tmp_path, {"user": "fixture", "uri": "postgresql://["})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    with pytest.raises(DatabaseConfigError, match="invalid uri"):
        load_profile("mysql", profile, tmp_path)


def test_clean_uri_without_credentials_is_accepted(tmp_path, monkeypatch):
    profile = _profile_with({"uri": ""})
    write_config(tmp_path, {"user": "fixture", "uri": "postgresql://localhost:5432/registry"})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    result = load_profile("mysql", profile, tmp_path)
    assert result["uri"] == "postgresql://localhost:5432/registry"


def test_uri_with_embedded_credentials_is_rejected(tmp_path, monkeypatch):
    profile = _profile_with({"uri": ""})
    write_config(tmp_path, {"user": "fixture", "uri": "postgresql://user:pw@localhost/db"})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    with pytest.raises(DatabaseConfigError, match="credentials in uri are not allowed"):
        load_profile("mysql", profile, tmp_path)


def test_malformed_uri_is_rejected(tmp_path, monkeypatch):
    profile = _profile_with({"uri": ""})
    write_config(tmp_path, {"user": "fixture", "uri": "postgresql://["})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    with pytest.raises(DatabaseConfigError, match="invalid uri"):
        load_profile("mysql", profile, tmp_path)


def test_clean_uri_without_credentials_is_accepted(tmp_path, monkeypatch):
    profile = _profile_with({"uri": ""})
    write_config(tmp_path, {"user": "fixture", "uri": "postgresql://localhost:5432/registry"})
    monkeypatch.setenv("MYSQL_PASSWORD", "fixture")
    result = load_profile("mysql", profile, tmp_path)
    assert result["uri"] == "postgresql://localhost:5432/registry"
