# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""AuditLogger file pipeline: JSON-lines writing and safe rotation.

Rotation must delete the oldest backup first, shift the chain (.n -> .n+1),
move the current log to .1 and start a fresh file — and a failure in any
single rename/removal step must degrade to a logged warning, never raise into
the audit path.
"""

import builtins
import json
import os

import pytest

from common.log.audit_logger import AuditLogger

pytestmark = pytest.mark.unit

BACKUP_COUNT = 4  # audit_log_backup_count default 5 -> backup_count = 4


@pytest.fixture
def audit(tmp_path):
    logger_obj = AuditLogger()
    logger_obj.max_size = 20  # bytes: tiny so a single entry overflows
    logger_obj.backup_count = BACKUP_COUNT
    logger_obj.log_file = str(tmp_path / "audit.log")
    return logger_obj


def _write(logger_obj, user="u"):
    logger_obj.audit({
        "operation_name": "Register Agent", "level": "MINOR",
        "result": "SUCCESS", "object_name": "AGENT",
        "details": {"n": 1}, "client_ip": "1.2.3.4", "user_name": user,
    })


def _seed(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_audit_writes_json_line_with_normalized_keys(audit):
    _write(audit, "svc_app")
    record = json.loads(open(audit.log_file, encoding="utf-8").read().strip())
    assert record["userName"] == "svc_app"
    assert record["clientIP"] == "1.2.3.4"
    assert record["operationName"] == "Register Agent"
    assert record["result"] == "SUCCESS"


def test_rotation_shifts_chain_and_starts_fresh_file(audit, tmp_path):
    for i in range(1, BACKUP_COUNT + 1):
        _seed(f"{audit.log_file}.{i}", f"backup-{i}\n")
    _seed(audit.log_file, "x" * 50)  # exceeds the tiny max_size

    _write(audit, "after-rotate")

    # oldest deleted first, then the chain shifted up: old .4 content in .5,
    # old .1 content in .2
    assert open(f"{audit.log_file}.{BACKUP_COUNT + 1}").read() == "backup-4\n"
    assert open(f"{audit.log_file}.2").read() == "backup-1\n"
    # previous main log moved to .1
    assert open(f"{audit.log_file}.1").read() == "x" * 50
    # fresh main file holds only the new entry
    records = [json.loads(line) for line in open(audit.log_file, encoding="utf-8")]
    assert len(records) == 1
    assert records[0]["userName"] == "after-rotate"


def test_failed_oldest_removal_degrades_to_warning(audit, monkeypatch):
    _seed(audit.log_file, "x" * 50)
    _seed(f"{audit.log_file}.{BACKUP_COUNT + 1}", "oldest\n")
    monkeypatch.setattr('common.log.audit_logger.os.remove',
                        lambda path: (_ for _ in ()).throw(OSError('disk full')))

    _write(audit, "u")  # must not raise despite remove failing

    assert os.path.exists(f"{audit.log_file}.{BACKUP_COUNT + 1}")


def test_failed_rename_degrades_to_warning(audit, monkeypatch):
    _seed(audit.log_file, "x" * 50)
    monkeypatch.setattr('common.log.audit_logger.os.rename',
                        lambda src, dst: (_ for _ in ()).throw(OSError('locked')))

    _write(audit, "u")  # rotation failures are logged, entry still lands

    assert "userName" in open(audit.log_file, encoding="utf-8").read()


def test_failed_chain_rename_degrades_to_warning(audit, monkeypatch):
    for i in range(1, BACKUP_COUNT + 1):
        _seed(f"{audit.log_file}.{i}", f"backup-{i}\n")
    _seed(audit.log_file, "x" * 50)
    monkeypatch.setattr('common.log.audit_logger.os.rename',
                        lambda src, dst: (_ for _ in ()).throw(OSError('locked')))

    _write(audit, "u")

    # every rename failed: the chain stays untouched and the entry is
    # appended to the current main file instead
    assert open(f"{audit.log_file}.1").read() == "backup-1\n"
    assert "userName" in open(audit.log_file, encoding="utf-8").read()


def test_failed_new_file_creation_degrades_to_warning(audit, monkeypatch):
    _seed(audit.log_file, "x" * 50)
    real_open = builtins.open

    def guarded_open(file, mode='r', *args, **kwargs):
        if mode == 'w':  # only the rotation's fresh-file creation fails
            raise OSError('no space')
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, 'open', guarded_open)
    _write(audit, "u")

    # rotation logged the creation failure; the entry append still worked
    assert "userName" in open(audit.log_file, encoding="utf-8").read()


def test_failed_main_rename_keeps_old_content(audit, tmp_path, monkeypatch):
    _seed(audit.log_file, "old-main\n")

    def rename_main_only(src, dst):
        if dst.endswith(".1"):
            raise OSError('locked')
        os.rename(src, dst)  # only fail moving the main file to .1

    monkeypatch.setattr('common.log.audit_logger.os.rename', rename_main_only)

    _write(audit, "u")

    # step 3 returned early: the old content stays in the main file and no
    # .1 backup appeared (a completed rotation would have moved it there)
    assert open(audit.log_file).read().startswith("old-main\n")
    assert not os.path.exists(f"{audit.log_file}.1")


def test_rotation_below_threshold_is_a_no_op(audit):
    _seed(audit.log_file, "small\n")
    audit._rotate_logs()
    assert open(audit.log_file).read() == "small\n"
    assert not os.path.exists(f"{audit.log_file}.1")
