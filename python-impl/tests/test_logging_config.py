"""结构化日志配置测试 — 验证 JSON 输出 + contextvars 传播"""
from __future__ import annotations

import json
import logging
from io import StringIO

import pytest
import structlog

from config.logging_config import configure_logging, get_logger


@pytest.fixture(scope="session", autouse=True)
def _setup_logging_once():
    """整个测试 session 只配置一次日志"""
    configure_logging()
    yield


@pytest.fixture(autouse=True)
def _per_test_logging(tmp_path):
    """每个测试用独立日志文件，隔离输出"""
    log_file = tmp_path / "test.log"
    handler = logging.FileHandler(log_file)
    # 使用 structlog ProcessorFormatter 输出 JSON（与生产配置一致）
    formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(),
    )
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)

    structlog.contextvars.clear_contextvars()

    yield log_file

    structlog.contextvars.clear_contextvars()
    root.removeHandler(handler)


class TestJsonOutput:
    def test_json_output_is_valid_json(self, _per_test_logging):
        """configure_logging 后，日志输出应为合法 JSON"""
        log = get_logger("test.json")
        log_file = _per_test_logging

        log.info("test.event", foo="bar", count=42)

        output = log_file.read_text().strip()
        parsed = json.loads(output)  # 不抛异常 = JSON 合法

        assert parsed["event"] == "test.event"
        assert parsed["level"] == "info"
        assert parsed["foo"] == "bar"
        assert parsed["count"] == 42
        assert "timestamp" in parsed

    def test_contextvars_propagate(self, _per_test_logging):
        """bind_contextvars 后，后续日志自动携带字段"""
        log = get_logger("test.ctx")
        log_file = _per_test_logging

        structlog.contextvars.bind_contextvars(request_id="rid-123", session_id="sid-456")
        log.info("test.with_context")

        output = log_file.read_text().strip()
        parsed = json.loads(output)

        assert parsed["request_id"] == "rid-123"
        assert parsed["session_id"] == "sid-456"

    def test_clear_contextvars_removes_fields(self, _per_test_logging):
        """clear_contextvars 后，字段不再出现"""
        log = get_logger("test.clear")
        log_file = _per_test_logging

        structlog.contextvars.bind_contextvars(request_id="rid-123")
        structlog.contextvars.clear_contextvars()
        log.info("test.after_clear")

        output = log_file.read_text().strip()
        parsed = json.loads(output)

        assert "request_id" not in parsed

    def test_log_levels(self, _per_test_logging):
        """不同级别日志 level 字段正确"""
        log = get_logger("test.levels")
        log_file = _per_test_logging

        log.debug("test.debug")
        log.info("test.info")
        log.warning("test.warning")
        log.error("test.error")

        outputs = [line for line in log_file.read_text().strip().split("\n") if line]
        levels = [json.loads(o)["level"] for o in outputs]

        # DEBUG 被 LOG_LEVEL=INFO 过滤，所以只有 info/warning/error
        assert "info" in levels
        assert "warning" in levels
        assert "error" in levels
