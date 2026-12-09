"""
A/B 测试框架 — 实验配置 + 流量分桶 + 指标对比 + 落盘
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any


class ExperimentStatus(str, Enum):
    DRAFT = "draft"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"


@dataclass
class ExperimentArm:
    name: str
    config: dict[str, Any] = field(default_factory=dict)
    traffic_percent: float = 50.0
    is_control: bool = False


@dataclass
class Experiment:
    id: str = ""
    name: str = ""
    description: str = ""
    status: ExperimentStatus = ExperimentStatus.DRAFT
    arms: list[ExperimentArm] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    started_at: str | None = None
    ended_at: str | None = None
    created_by: str = ""


@dataclass
class ExperimentEvent:
    experiment_id: str
    arm_name: str
    user_id: str
    session_id: str
    event_type: str  # exposure / metric
    metric_name: str | None = None
    metric_value: float | None = None
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _welch_pvalue(a: list[float], b: list[float]) -> float | None:
    """Welch t 检验双侧 p 值（正态近似）；样本不足返回 None"""
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None
    m1 = sum(a) / n1
    m2 = sum(b) / n2
    v1 = sum((x - m1) ** 2 for x in a) / (n1 - 1)
    v2 = sum((x - m2) ** 2 for x in b) / (n2 - 1)
    se2 = v1 / n1 + v2 / n2
    if se2 <= 0:
        return 1.0 if abs(m1 - m2) < 1e-12 else 0.0
    t = abs(m1 - m2) / math.sqrt(se2)
    return float(max(0.0, min(1.0, 2.0 * (1.0 - _norm_cdf(t)))))


def _metric_stats(values: list[float]) -> dict[str, float | int]:
    n = len(values)
    if n == 0:
        return {"n": 0, "count": 0, "mean": 0.0, "std": 0.0, "min": 0.0, "max": 0.0}
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / max(1, n - 1)
    return {
        "n": n,
        "count": n,
        "mean": round(mean, 4),
        "std": round(variance ** 0.5, 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


class ABTestFramework:
    """A/B 测试框架（JSON 落盘）"""

    def __init__(self, persist_path: str | None = None):
        self._persist_path = Path(
            persist_path or os.getenv("EXPERIMENT_STORE_PATH", "./data/experiments.json")
        )
        self._experiments: dict[str, Experiment] = {}
        self._events: list[ExperimentEvent] = []
        self.load()

    def load(self) -> None:
        if not self._persist_path.exists():
            return
        try:
            raw = json.loads(self._persist_path.read_text(encoding="utf-8"))
        except Exception:
            return
        exps = {}
        for item in raw.get("experiments", []):
            arms = [
                ExperimentArm(
                    name=a.get("name", ""),
                    config=a.get("config") or {},
                    traffic_percent=float(a.get("traffic_percent", 50)),
                    is_control=bool(a.get("is_control", False)),
                )
                for a in item.get("arms", [])
            ]
            status_raw = item.get("status", "draft")
            try:
                status = ExperimentStatus(status_raw)
            except ValueError:
                status = ExperimentStatus.DRAFT
            exp = Experiment(
                id=item["id"],
                name=item.get("name", ""),
                description=item.get("description", ""),
                status=status,
                arms=arms,
                metrics=list(item.get("metrics") or []),
                created_at=item.get("created_at") or datetime.utcnow().isoformat(),
                started_at=item.get("started_at"),
                ended_at=item.get("ended_at"),
                created_by=item.get("created_by", ""),
            )
            exps[exp.id] = exp
        events = []
        for e in raw.get("events", []):
            events.append(ExperimentEvent(
                experiment_id=e["experiment_id"],
                arm_name=e.get("arm_name", ""),
                user_id=e.get("user_id", ""),
                session_id=e.get("session_id", ""),
                event_type=e.get("event_type", "metric"),
                metric_name=e.get("metric_name"),
                metric_value=e.get("metric_value"),
                timestamp=e.get("timestamp") or datetime.utcnow().isoformat(),
            ))
        self._experiments = exps
        self._events = events

    def save(self) -> None:
        self._persist_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "experiments": [
                {
                    "id": e.id,
                    "name": e.name,
                    "description": e.description,
                    "status": e.status.value,
                    "arms": [asdict(a) for a in e.arms],
                    "metrics": e.metrics,
                    "created_at": e.created_at,
                    "started_at": e.started_at,
                    "ended_at": e.ended_at,
                    "created_by": e.created_by,
                }
                for e in self._experiments.values()
            ],
            "events": [asdict(ev) for ev in self._events[-5000:]],
        }
        tmp = self._persist_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._persist_path)

    def create_experiment(
        self,
        name: str,
        description: str = "",
        arms: list[dict] | None = None,
        metrics: list[str] | None = None,
        created_by: str = "system",
    ) -> Experiment:
        exp_id = f"exp-{hashlib.md5(f'{name}:{time.time()}'.encode()).hexdigest()[:8]}"
        arm_list: list[ExperimentArm] = []
        if arms:
            for arm in arms:
                arm_list.append(ExperimentArm(
                    name=str(arm.get("name", "")).strip() or "arm",
                    config=arm.get("config") or {},
                    traffic_percent=float(arm.get("traffic_percent", 50.0)),
                    is_control=bool(arm.get("is_control", False)),
                ))
        if arm_list and not any(a.is_control for a in arm_list):
            arm_list[0].is_control = True

        exp = Experiment(
            id=exp_id,
            name=name,
            description=description,
            arms=arm_list,
            metrics=metrics or ["conversion", "satisfaction", "aht"],
            created_by=created_by,
        )
        self._experiments[exp_id] = exp
        self.save()
        return exp

    def start(self, exp_id: str) -> bool:
        exp = self._experiments.get(exp_id)
        if not exp or exp.status not in (ExperimentStatus.DRAFT, ExperimentStatus.PAUSED):
            return False
        # 同时只允许一个 running，避免对话分流冲突
        for other in self._experiments.values():
            if other.id != exp_id and other.status == ExperimentStatus.RUNNING:
                other.status = ExperimentStatus.PAUSED
        exp.status = ExperimentStatus.RUNNING
        exp.started_at = datetime.utcnow().isoformat()
        self.save()
        return True

    def pause(self, exp_id: str) -> bool:
        exp = self._experiments.get(exp_id)
        if not exp or exp.status != ExperimentStatus.RUNNING:
            return False
        exp.status = ExperimentStatus.PAUSED
        self.save()
        return True

    def stop(self, exp_id: str) -> bool:
        exp = self._experiments.get(exp_id)
        if not exp or exp.status in (ExperimentStatus.COMPLETED, ExperimentStatus.DRAFT):
            return False
        exp.status = ExperimentStatus.COMPLETED
        exp.ended_at = datetime.utcnow().isoformat()
        self.save()
        return True

    def get_running_experiment(self) -> Experiment | None:
        for exp in self._experiments.values():
            if exp.status == ExperimentStatus.RUNNING:
                return exp
        return None

    def _has_exposure(self, exp_id: str, user_id: str) -> bool:
        return any(
            e.experiment_id == exp_id
            and e.user_id == user_id
            and e.event_type == "exposure"
            for e in self._events
        )

    def assign_arm(
        self,
        exp_id: str,
        user_id: str,
        session_id: str = "",
    ) -> ExperimentArm | None:
        """一致性 hash 分桶；同一用户稳定落同一臂，曝光只记一次"""
        exp = self._experiments.get(exp_id)
        if not exp or exp.status != ExperimentStatus.RUNNING or not exp.arms:
            return None

        bucket = int(hashlib.md5(f"{exp_id}:{user_id}".encode()).hexdigest(), 16) % 10000
        cumulative = 0.0
        chosen: ExperimentArm | None = None
        for arm in exp.arms:
            cumulative += arm.traffic_percent * 100
            if bucket < cumulative:
                chosen = arm
                break
        if chosen is None:
            chosen = exp.arms[0]

        if not self._has_exposure(exp_id, user_id):
            self._events.append(ExperimentEvent(
                experiment_id=exp_id,
                arm_name=chosen.name,
                user_id=user_id,
                session_id=session_id,
                event_type="exposure",
            ))
            self.save()
        return chosen

    def record_metric(
        self,
        exp_id: str,
        arm_name: str,
        user_id: str,
        session_id: str,
        metric_name: str,
        metric_value: float,
        *,
        persist: bool = True,
    ) -> None:
        self._events.append(ExperimentEvent(
            experiment_id=exp_id,
            arm_name=arm_name,
            user_id=user_id,
            session_id=session_id,
            event_type="metric",
            metric_name=metric_name,
            metric_value=metric_value,
        ))
        if persist:
            self.save()

    def get_comparison(self, exp_id: str) -> dict[str, Any]:
        exp = self._experiments.get(exp_id)
        if not exp:
            return {"error": "实验不存在"}

        raw: dict[str, dict[str, list[float]]] = {}
        for event in self._events:
            if event.experiment_id != exp_id or event.event_type != "metric":
                continue
            if event.metric_name is None or event.metric_value is None:
                continue
            raw.setdefault(event.arm_name, {}).setdefault(event.metric_name, []).append(
                float(event.metric_value)
            )

        control = next((a for a in exp.arms if a.is_control), exp.arms[0] if exp.arms else None)
        control_name = control.name if control else None
        arms_out: list[dict[str, Any]] = []
        arms_map: dict[str, Any] = {}

        for arm in exp.arms:
            metrics_out: dict[str, Any] = {}
            for metric_name, values in raw.get(arm.name, {}).items():
                metrics_out[metric_name] = _metric_stats(values)
            vs_control: dict[str, Any] | None = None
            if control_name and arm.name != control_name:
                vs_control = {}
                for metric_name, values in raw.get(arm.name, {}).items():
                    base = raw.get(control_name, {}).get(metric_name, [])
                    p = _welch_pvalue(values, base)
                    mean_t = sum(values) / len(values) if values else 0.0
                    mean_c = sum(base) / len(base) if base else 0.0
                    vs_control[metric_name] = {
                        "p_value": None if p is None else round(p, 4),
                        "significant": bool(p is not None and p < 0.05),
                        "mean_diff": round(mean_t - mean_c, 4),
                        "method": "welch_t",
                        "sample_ok": p is not None,
                    }
            entry = {
                "name": arm.name,
                "is_control": arm.is_control,
                "traffic_percent": arm.traffic_percent,
                "config": arm.config,
                "metrics": metrics_out,
                "vs_control": vs_control,
            }
            arms_out.append(entry)
            # 兼容旧测试：arms_map[arm][metric] = stats
            arms_map[arm.name] = {
                m: {**stats} for m, stats in metrics_out.items()
            }

        return {
            "experiment_id": exp_id,
            "experiment_name": exp.name,
            "name": exp.name,
            "status": exp.status.value,
            "arms": arms_out,
            "arms_by_name": arms_map,
        }

    def list_experiments(self, status: ExperimentStatus | None = None) -> list[Experiment]:
        exps = list(self._experiments.values())
        if status:
            exps = [e for e in exps if e.status == status]
        exps.sort(key=lambda e: e.created_at, reverse=True)
        return exps

    def apply_to_chat(
        self,
        *,
        user_id: str,
        session_id: str,
        response_text: str,
        duration_ms: float,
        success: bool,
    ) -> tuple[str, dict[str, Any] | None]:
        """
        对话主链路挂钩：分流 → 可选改写回复前后缀 → 记 aht/conversion。
        返回 (最终文案, experiment 元数据或 None)
        """
        exp = self.get_running_experiment()
        if not exp:
            return response_text, None
        uid = user_id or "anonymous"
        arm = self.assign_arm(exp.id, uid, session_id=session_id)
        if not arm:
            return response_text, None

        cfg = arm.config or {}
        prefix = str(cfg.get("reply_prefix") or "")
        suffix = str(cfg.get("reply_suffix") or "")
        text = f"{prefix}{response_text}{suffix}" if (prefix or suffix) else response_text

        self.record_metric(exp.id, arm.name, uid, session_id, "aht", float(duration_ms), persist=False)
        self.record_metric(
            exp.id, arm.name, uid, session_id, "conversion", 1.0 if success else 0.0, persist=False,
        )
        self.save()
        return text, {
            "experiment_id": exp.id,
            "experiment_name": exp.name,
            "arm_name": arm.name,
            "is_control": arm.is_control,
            "config": cfg,
        }


# 全局单例
ab_test = ABTestFramework()
