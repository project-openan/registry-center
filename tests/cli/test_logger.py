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
"""
CLI framework logging system tests

Tests CLILogger logging functionality and log level control.
"""

import pytest
import os
import tempfile
from pathlib import Path
from loguru import logger
from agent_registry.cli.logger import CLILogger, cli_logger

pytestmark = pytest.mark.unit


class TestCLILogger:
    """CLILogger basic tests"""
    
    def setup_method(self):
        """setup before each test method"""
        self.temp_dir = tempfile.mkdtemp()
        self.log_file = os.path.join(self.temp_dir, "test_cli.log")
        self.test_logger = CLILogger(
            log_file=self.log_file,
            level="DEBUG"
        )
    
    def teardown_method(self):
        """cleanup after each test method"""
        logger.remove()
        CLILogger._instance = None
        CLILogger._initialized = False
        if os.path.exists(self.temp_dir):
            for file in os.listdir(self.temp_dir):
                file_path = os.path.join(self.temp_dir, file)
                if os.path.isfile(file_path):
                    os.remove(file_path)
            os.rmdir(self.temp_dir)
    
    def test_singleton_pattern(self):
        """should be singleton pattern"""
        logger1 = CLILogger(log_file=self.log_file)
        logger2 = CLILogger(log_file=self.log_file)
        assert logger1 is logger2
    
    def test_log_file_created(self):
        """log file should be created"""
        self.test_logger.info("test message")
        assert os.path.exists(self.log_file)
    
    def test_info_log(self):
        """INFO log should write to file"""
        self.test_logger.info("test info message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "INFO" in content
        assert "test info message" in content
    
    def test_debug_log(self):
        """DEBUG log should write to file (level set to DEBUG)"""
        self.test_logger.debug("test debug message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "DEBUG" in content
        assert "test debug message" in content
    
    def test_warning_log(self):
        """WARNING log should write to file"""
        self.test_logger.warning("test warning message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "WARNING" in content
        assert "test warning message" in content
    
    def test_error_log(self):
        """ERROR log should write to file"""
        self.test_logger.error("test error message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "ERROR" in content
        assert "test error message" in content
    
    def test_exception_log_with_trace(self):
        """EXCEPTION log should include stack trace"""
        try:
            raise ValueError("test exception")
        except ValueError as e:
            self.test_logger.exception("caught exception")
        
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "ERROR" in content
        assert "caught exception" in content
        assert "ValueError" in content


class TestCommandLogging:
    """Command audit logging tests"""
    
    def setup_method(self):
        """setup before each test method"""
        self.temp_dir = tempfile.mkdtemp()
        self.log_file = os.path.join(self.temp_dir, "test_cli.log")
        self.test_logger = CLILogger(
            log_file=self.log_file,
            level="DEBUG"
        )
    
    def teardown_method(self):
        """cleanup after each test method"""
        logger.remove()
        CLILogger._instance = None
        CLILogger._initialized = False
        if os.path.exists(self.temp_dir):
            for file in os.listdir(self.temp_dir):
                file_path = os.path.join(self.temp_dir, file)
                if os.path.isfile(file_path):
                    os.remove(file_path)
            os.rmdir(self.temp_dir)
    
    def test_log_command_start(self):
        """command start log"""
        self.test_logger.log_command_start("agent list", {"org": "MyOrg"})
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "COMMAND_START" in content
        assert "agent list" in content
        assert "org" in content
    
    def test_log_command_start_empty_args(self):
        """command start log (empty args)"""
        self.test_logger.log_command_start("start", {})
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "COMMAND_START" in content
        assert "args={}" in content
    
    def test_log_command_end_success(self):
        """command end log (success)"""
        self.test_logger.log_command_end("agent list", 0, 0.5)
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "COMMAND_END" in content
        assert "SUCCESS" in content
        assert "exit_code=0" in content
    
    def test_log_command_end_failed(self):
        """command end log (failed)"""
        self.test_logger.log_command_end("agent query", 2, 0.3)
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "COMMAND_END" in content
        assert "FAILED" in content
        assert "exit_code=2" in content
    
    def test_log_command_error_without_trace(self):
        """command error log (no stack trace)"""
        error = ValueError("invalid argument")
        self.test_logger.log_command_error("agent query", error, include_trace=False)
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "COMMAND_ERROR" in content
        assert "ValueError" in content
        assert "invalid argument" in content
    
    def test_log_command_error_with_trace(self):
        """command error log (with stack trace)"""
        try:
            raise ValueError("test error")
        except ValueError as e:
            self.test_logger.log_command_error("start", e, include_trace=True)
        
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "COMMAND_ERROR" in content
        assert "ValueError" in content


class TestLogLevelControl:
    """Log level control tests"""
    
    def setup_method(self):
        """setup before each test method"""
        self.temp_dir = tempfile.mkdtemp()
        self.log_file = os.path.join(self.temp_dir, "test_cli.log")
    
    def teardown_method(self):
        """cleanup after each test method"""
        logger.remove()
        CLILogger._instance = None
        CLILogger._initialized = False
        if os.path.exists(self.temp_dir):
            for file in os.listdir(self.temp_dir):
                file_path = os.path.join(self.temp_dir, file)
                if os.path.isfile(file_path):
                    os.remove(file_path)
            os.rmdir(self.temp_dir)
    
    def test_set_level_debug(self):
        """set to DEBUG level"""
        test_logger = CLILogger(log_file=self.log_file, level="DEBUG")
        test_logger.debug("debug message")
        test_logger.info("info message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "debug message" in content
        assert "info message" in content
    
    def test_set_level_info(self):
        """set to INFO level"""
        test_logger = CLILogger(log_file=self.log_file, level="INFO")
        test_logger.debug("debug message")
        test_logger.info("info message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "debug message" not in content
        assert "info message" in content
    
    def test_set_level_warning(self):
        """set to WARNING level"""
        test_logger = CLILogger(log_file=self.log_file, level="WARNING")
        test_logger.debug("debug message")
        test_logger.info("info message")
        test_logger.warning("warning message")
        test_logger.error("error message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "debug message" not in content
        assert "info message" not in content
        assert "warning message" in content
        assert "error message" in content
    
    def test_set_level_error(self):
        """set to ERROR level"""
        test_logger = CLILogger(log_file=self.log_file, level="ERROR")
        test_logger.info("info message")
        test_logger.warning("warning message")
        test_logger.error("error message")
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "info message" not in content
        assert "warning message" not in content
        assert "error message" in content
    
    def test_set_level_invalid(self):
        """setting invalid level should raise exception"""
        test_logger = CLILogger(log_file=self.log_file)
        with pytest.raises(ValueError):
            test_logger.set_level("INVALID")
    
    def test_dynamic_level_change(self):
        """dynamic log level switching"""
        test_logger = CLILogger(log_file=self.log_file, level="DEBUG")
        test_logger.debug("before change")
        
        test_logger.set_level("WARNING")
        test_logger.debug("after change should not appear")
        test_logger.warning("warning after change")
        
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "before change" in content
        assert "warning after change" in content
        assert "after change should not appear" not in content


class TestConsoleOutput:
    """Console output tests"""
    
    def setup_method(self):
        """setup before each test method"""
        self.temp_dir = tempfile.mkdtemp()
        self.log_file = os.path.join(self.temp_dir, "test_cli.log")
        self.test_logger = CLILogger(log_file=self.log_file)
    
    def teardown_method(self):
        """cleanup after each test method"""
        logger.remove()
        CLILogger._instance = None
        CLILogger._initialized = False
        if os.path.exists(self.temp_dir):
            for file in os.listdir(self.temp_dir):
                file_path = os.path.join(self.temp_dir, file)
                if os.path.isfile(file_path):
                    os.remove(file_path)
            os.rmdir(self.temp_dir)
    
    def test_enable_console_output(self):
        """enable console output"""
        self.test_logger.enable_console_output()
        assert self.test_logger._console_handler_id is not None
    
    def test_disable_console_output(self):
        """disable console output"""
        self.test_logger.enable_console_output()
        self.test_logger.disable_console_output()
        assert self.test_logger._console_handler_id is None
    
    def test_console_output_idempotent(self):
        """multiple enable console output should be idempotent"""
        self.test_logger.enable_console_output()
        first_id = self.test_logger._console_handler_id
        self.test_logger.enable_console_output()
        second_id = self.test_logger._console_handler_id
        assert first_id == second_id


class TestGlobalLogger:
    """Global cli_logger tests"""
    
    def test_global_logger_exists(self):
        """global cli_logger should exist"""
        from agent_registry.cli.logger import cli_logger
        assert cli_logger is not None
        assert isinstance(cli_logger, CLILogger)
    
    def test_global_logger_is_singleton(self):
        """global cli_logger should be singleton"""
        from agent_registry.cli.logger import cli_logger as logger1
        from agent_registry.cli.logger import cli_logger as logger2
        assert logger1 is logger2
    
    def test_get_log_file_path(self):
        """get log file path"""
        path = cli_logger.get_log_file_path()
        assert isinstance(path, Path)
        assert path.name == "cli.log"
        assert "log" in str(path)


class TestArgsFormatting:
    """Argument formatting tests"""
    
    def setup_method(self):
        self.temp_dir = tempfile.mkdtemp()
        self.log_file = os.path.join(self.temp_dir, "test_cli.log")
        self.test_logger = CLILogger(log_file=self.log_file, level="DEBUG")
    
    def teardown_method(self):
        logger.remove()
        CLILogger._instance = None
        CLILogger._initialized = False
        if os.path.exists(self.temp_dir):
            for file in os.listdir(self.temp_dir):
                file_path = os.path.join(self.temp_dir, file)
                if os.path.isfile(file_path):
                    os.remove(file_path)
            os.rmdir(self.temp_dir)
    
    def test_private_args_filtered(self):
        """private arguments should be filtered"""
        self.test_logger.log_command_start("test", {
            "public_arg": "value",
            "_private_arg": "hidden",
            "_command": "should_not_show"
        })
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        assert "public_arg" in content
        assert "_private_arg" not in content
        assert "_command" not in content