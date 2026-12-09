"""会话回放单元测试"""

import os
import tempfile
from pathlib import Path

import pytest

# 避免创建真实 LLM 客户端
os.environ.setdefault("OPENAI_API_KEY", "sk-test-mock-key")

from api.session_replay import (
    SessionRecorder, ReplayEventType, recorder,
    record_agent_start, record_agent_end, record_tool_call,
    record_response, record_error, record_compliance_check,
)


def _fresh_recorder() -> SessionRecorder:
    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    tmp.close()
    Path(tmp.name).unlink(missing_ok=True)
    return SessionRecorder(persist_path=tmp.name, auto_load=False)


class TestSessionRecorder:
    """会话记录器测试"""

    def setup_method(self):
        self.recorder = _fresh_recorder()

    def test_record_event(self):
        """记录事件"""
        event = self.recorder.record(
            session_id="sess_1",
            event_type=ReplayEventType.AGENT_START,
            agent_name="supervisor",
            data={"message": "hello"},
        )
        assert event.session_id == "sess_1"
        assert event.event_type == "agent_start"
        assert event.agent_name == "supervisor"
        assert event.data == {"message": "hello"}

    def test_get_events(self):
        """获取事件列表"""
        self.recorder.record("sess_1", ReplayEventType.AGENT_START, "agent_a")
        self.recorder.record("sess_1", ReplayEventType.AGENT_END, "agent_a")
        self.recorder.record("sess_2", ReplayEventType.AGENT_START, "agent_b")

        events = self.recorder.get_events("sess_1")
        assert len(events) == 2
        assert all(e.session_id == "sess_1" for e in events)

    def test_get_events_empty(self):
        """空会话"""
        events = self.recorder.get_events("nonexistent")
        assert events == []

    def test_get_timeline(self):
        """获取时间线"""
        self.recorder.record("sess_1", ReplayEventType.MESSAGE_RECEIVED)
        self.recorder.record("sess_1", ReplayEventType.AGENT_START, "supervisor")
        self.recorder.record("sess_1", ReplayEventType.AGENT_END, "supervisor")

        timeline = self.recorder.get_timeline("sess_1")
        assert len(timeline) == 3
        assert timeline[0]["event_type"] == "message_received"
        assert timeline[1]["event_type"] == "agent_start"
        assert timeline[2]["event_type"] == "agent_end"
        # 相对时间递增
        assert timeline[0]["relative_time_ms"] <= timeline[1]["relative_time_ms"]

    def test_get_replay(self):
        """获取完整回放"""
        self.recorder.record("sess_1", ReplayEventType.MESSAGE_RECEIVED)
        self.recorder.record("sess_1", ReplayEventType.AGENT_START, "supervisor")
        self.recorder.record("sess_1", ReplayEventType.AGENT_END, "supervisor", duration_ms=150.0)
        self.recorder.record("sess_1", ReplayEventType.RESPONSE_GENERATED)

        replay = self.recorder.get_replay("sess_1")
        assert replay["session_id"] == "sess_1"
        assert replay["event_count"] == 4
        assert replay["agent_counts"]["supervisor"] == 2
        assert replay["error_count"] == 0
        assert len(replay["events"]) == 4

    def test_get_replay_empty(self):
        """空回放"""
        replay = self.recorder.get_replay("nonexistent")
        assert replay["events"] == []
        assert replay["summary"] == {}

    def test_list_sessions(self):
        """列出会话"""
        self.recorder.record("sess_1", ReplayEventType.MESSAGE_RECEIVED)
        self.recorder.record("sess_2", ReplayEventType.MESSAGE_RECEIVED)

        sessions = self.recorder.list_sessions()
        assert len(sessions) == 2
        session_ids = {s["session_id"] for s in sessions}
        assert "sess_1" in session_ids
        assert "sess_2" in session_ids

    def test_clear_session(self):
        """清除会话"""
        self.recorder.record("sess_1", ReplayEventType.MESSAGE_RECEIVED)
        result = self.recorder.clear_session("sess_1")
        assert result is True
        assert self.recorder.get_events("sess_1") == []

    def test_clear_nonexistent(self):
        """清除不存在的会话"""
        result = self.recorder.clear_session("nonexistent")
        assert result is False

    def test_export_session(self):
        """导出会话"""
        self.recorder.record("sess_1", ReplayEventType.MESSAGE_RECEIVED)
        json_str = self.recorder.export_session("sess_1")
        assert "sess_1" in json_str
        assert "message_received" in json_str

    def test_lru_eviction(self):
        """LRU 淘汰"""
        rec = SessionRecorder(max_sessions=3)
        rec.record("sess_1", ReplayEventType.MESSAGE_RECEIVED)
        rec.record("sess_2", ReplayEventType.MESSAGE_RECEIVED)
        rec.record("sess_3", ReplayEventType.MESSAGE_RECEIVED)
        rec.record("sess_4", ReplayEventType.MESSAGE_RECEIVED)  # 应淘汰 sess_1

        assert len(rec.get_events("sess_1")) == 0
        assert len(rec.get_events("sess_4")) == 1

    def test_error_count(self):
        """错误计数"""
        self.recorder.record("sess_1", ReplayEventType.AGENT_START, "agent_a")
        self.recorder.record("sess_1", ReplayEventType.ERROR, "agent_a", data={"error": "timeout"})
        self.recorder.record("sess_1", ReplayEventType.ERROR, "agent_b", data={"error": "fail"})

        replay = self.recorder.get_replay("sess_1")
        assert replay["error_count"] == 2

    def test_tool_call_count(self):
        """工具调用计数"""
        self.recorder.record("sess_1", ReplayEventType.TOOL_CALL, data={"tool": "order_query"})
        self.recorder.record("sess_1", ReplayEventType.TOOL_CALL, data={"tool": "ticket_create"})

        replay = self.recorder.get_replay("sess_1")
        assert replay["tool_call_count"] == 2


class TestConvenienceFunctions:
    """便捷记录函数测试"""

    def test_record_agent_start(self):
        """记录 Agent 开始"""
        event = record_agent_start("sess_1", "supervisor", {"msg": "hi"})
        assert event.event_type == "agent_start"
        assert event.agent_name == "supervisor"

    def test_record_agent_end(self):
        """记录 Agent 结束"""
        event = record_agent_end("sess_1", "supervisor", {"result": "ok"}, duration_ms=100)
        assert event.event_type == "agent_end"
        assert event.duration_ms == 100

    def test_record_tool_call(self):
        """记录工具调用"""
        event = record_tool_call("sess_1", "order_query", {"order_id": "123"})
        assert event.event_type == "tool_call"
        assert event.data["tool"] == "order_query"

    def test_record_response(self):
        """记录响应"""
        event = record_response("sess_1", "回复内容", intent="faq")
        assert event.event_type == "response_generated"
        assert event.data["intent"] == "faq"

    def test_record_error(self):
        """记录错误"""
        event = record_error("sess_1", "连接超时", "supervisor")
        assert event.event_type == "error"
        assert event.data["error"] == "连接超时"

    def test_record_compliance_check(self):
        """记录合规检查"""
        event = record_compliance_check("sess_1", True, {"sensitive": False})
        assert event.event_type == "compliance_check"
        assert event.data["passed"] is True


class TestGlobalRecorder:
    """全局记录器测试"""

    def test_global_recorder_exists(self):
        """全局记录器存在"""
        assert recorder is not None
        assert isinstance(recorder, SessionRecorder)
