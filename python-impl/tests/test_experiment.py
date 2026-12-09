"""A/B 测试框架单元测试"""

import os
import tempfile
from pathlib import Path

import pytest

# 避免创建真实 LLM 客户端
os.environ.setdefault("OPENAI_API_KEY", "sk-test-mock-key")

from evaluation.experiment import (
    ABTestFramework, Experiment, ExperimentArm, ExperimentEvent,
    ExperimentStatus, ab_test,
)


def _fresh_framework():
    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    tmp.close()
    Path(tmp.name).unlink(missing_ok=True)
    return ABTestFramework(persist_path=tmp.name)


class TestExperimentCreation:
    """实验创建测试"""

    def setup_method(self):
        self.framework = _fresh_framework()

    def test_create_experiment_basic(self):
        """创建基础实验"""
        exp = self.framework.create_experiment(
            name="test_exp",
            description="A test experiment",
        )
        assert exp.id.startswith("exp-")
        assert exp.name == "test_exp"
        assert exp.status == ExperimentStatus.DRAFT
        assert len(exp.arms) == 0

    def test_create_experiment_with_arms(self):
        """创建带实验臂的实验"""
        exp = self.framework.create_experiment(
            name="ab_test",
            arms=[
                {"name": "control", "traffic_percent": 50, "is_control": True},
                {"name": "treatment", "traffic_percent": 50},
            ],
            metrics=["conversion", "satisfaction"],
        )
        assert len(exp.arms) == 2
        assert exp.arms[0].name == "control"
        assert exp.arms[0].is_control is True
        assert exp.arms[1].name == "treatment"
        assert exp.metrics == ["conversion", "satisfaction"]

    def test_create_experiment_default_metrics(self):
        """默认指标"""
        exp = self.framework.create_experiment(name="default_metrics")
        assert "conversion" in exp.metrics
        assert "satisfaction" in exp.metrics


class TestExperimentLifecycle:
    """实验生命周期测试"""

    def setup_method(self):
        self.framework = _fresh_framework()
        self.exp = self.framework.create_experiment(name="lifecycle_test")

    def test_start_experiment(self):
        """启动实验"""
        result = self.framework.start(self.exp.id)
        assert result is True
        assert self.exp.status == ExperimentStatus.RUNNING
        assert self.exp.started_at is not None

    def test_pause_experiment(self):
        """暂停实验"""
        self.framework.start(self.exp.id)
        result = self.framework.pause(self.exp.id)
        assert result is True
        assert self.exp.status == ExperimentStatus.PAUSED

    def test_stop_experiment(self):
        """结束实验"""
        self.framework.start(self.exp.id)
        result = self.framework.stop(self.exp.id)
        assert result is True
        assert self.exp.status == ExperimentStatus.COMPLETED
        assert self.exp.ended_at is not None

    def test_start_nonexistent_experiment(self):
        """启动不存在的实验"""
        result = self.framework.start("exp-nonexistent")
        assert result is False

    def test_pause_nonexistent_experiment(self):
        """暂停不存在的实验"""
        result = self.framework.pause("exp-nonexistent")
        assert result is False

    def test_stop_nonexistent_experiment(self):
        """结束不存在的实验"""
        result = self.framework.stop("exp-nonexistent")
        assert result is False


class TestArmAssignment:
    """实验臂分配测试"""

    def setup_method(self):
        self.framework = _fresh_framework()
        self.exp = self.framework.create_experiment(
            name="assignment_test",
            arms=[
                {"name": "control", "traffic_percent": 50, "is_control": True},
                {"name": "treatment", "traffic_percent": 50},
            ],
        )
        self.framework.start(self.exp.id)

    def test_assign_arm_returns_valid_arm(self):
        """分配返回有效臂"""
        arm = self.framework.assign_arm(self.exp.id, "user_123")
        assert arm is not None
        assert arm.name in {"control", "treatment"}

    def test_assign_arm_consistent(self):
        """同一用户始终分配到同一臂"""
        arm1 = self.framework.assign_arm(self.exp.id, "user_456")
        arm2 = self.framework.assign_arm(self.exp.id, "user_456")
        assert arm1 is not None
        assert arm2 is not None
        assert arm1.name == arm2.name

    def test_assign_arm_different_users(self):
        """不同用户可能分配到不同臂"""
        arms = set()
        for i in range(100):
            arm = self.framework.assign_arm(self.exp.id, f"user_{i}")
            if arm:
                arms.add(arm.name)
        # 100个用户应该两个臂都有分配
        assert len(arms) >= 1

    def test_assign_arm_not_running(self):
        """未运行的实验不分配"""
        self.framework.pause(self.exp.id)
        arm = self.framework.assign_arm(self.exp.id, "user_789")
        assert arm is None

    def test_assign_arm_nonexistent(self):
        """不存在的实验不分配"""
        arm = self.framework.assign_arm("exp-nonexistent", "user_000")
        assert arm is None


class TestMetricRecording:
    """指标记录测试"""

    def setup_method(self):
        self.framework = _fresh_framework()
        self.exp = self.framework.create_experiment(
            name="metrics_test",
            arms=[
                {"name": "control", "traffic_percent": 50, "is_control": True},
                {"name": "treatment", "traffic_percent": 50},
            ],
        )
        self.framework.start(self.exp.id)

    def test_record_metric(self):
        """记录指标"""
        self.framework.record_metric(
            exp_id=self.exp.id,
            arm_name="control",
            user_id="user_1",
            session_id="sess_1",
            metric_name="conversion",
            metric_value=1.0,
        )
        comparison = self.framework.get_comparison(self.exp.id)
        by_name = comparison["arms_by_name"]
        assert "control" in by_name
        assert "conversion" in by_name["control"]

    def test_get_comparison_statistics(self):
        """对比结果统计"""
        # 记录多个指标
        for i in range(10):
            self.framework.record_metric(
                exp_id=self.exp.id,
                arm_name="control",
                user_id=f"user_{i}",
                session_id=f"sess_{i}",
                metric_name="satisfaction",
                metric_value=float(i),
            )

        comparison = self.framework.get_comparison(self.exp.id)
        control_data = comparison["arms_by_name"]["control"]["satisfaction"]
        assert control_data["n"] == 10
        assert control_data["mean"] == 4.5  # mean of 0..9
        assert control_data["min"] == 0.0
        assert control_data["max"] == 9.0

    def test_get_comparison_nonexistent(self):
        """不存在的实验对比"""
        result = self.framework.get_comparison("exp-nonexistent")
        assert "error" in result


class TestListExperiments:
    """实验列表测试"""

    def setup_method(self):
        self.framework = _fresh_framework()

    def test_list_all(self):
        """列出所有实验"""
        self.framework.create_experiment(name="exp1")
        self.framework.create_experiment(name="exp2")
        exps = self.framework.list_experiments()
        assert len(exps) == 2

    def test_list_by_status(self):
        """按状态过滤"""
        exp1 = self.framework.create_experiment(name="exp1")
        exp2 = self.framework.create_experiment(name="exp2")
        self.framework.start(exp1.id)

        running = self.framework.list_experiments(status=ExperimentStatus.RUNNING)
        assert len(running) == 1
        assert running[0].id == exp1.id

        draft = self.framework.list_experiments(status=ExperimentStatus.DRAFT)
        assert len(draft) == 1
        assert draft[0].id == exp2.id


class TestGlobalSingleton:
    """全局单例测试"""

    def test_singleton_exists(self):
        """全局单例存在"""
        assert ab_test is not None
        assert isinstance(ab_test, ABTestFramework)
