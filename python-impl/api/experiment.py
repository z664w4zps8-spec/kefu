"""
实验管理 API — A/B 测试实验的 CRUD 与指标查询

端点：
- POST   /api/experiments              创建实验
- GET    /api/experiments              列出实验
- GET    /api/experiments/{exp_id}      获取实验详情
- POST   /api/experiments/{exp_id}/start   启动实验
- POST   /api/experiments/{exp_id}/pause   暂停实验
- POST   /api/experiments/{exp_id}/stop    结束实验
- POST   /api/experiments/{exp_id}/assign  分配实验臂
- POST   /api/experiments/{exp_id}/record  记录指标
- GET    /api/experiments/{exp_id}/comparison  获取对比结果
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from api.response import ok
from evaluation.experiment import ExperimentStatus, ab_test

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


# ── 请求/响应模型 ──

class CreateExperimentRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    arms: list[dict[str, Any]] = Field(
        default_factory=lambda: [
            {"name": "control", "traffic_percent": 50, "is_control": True},
            {"name": "treatment", "traffic_percent": 50},
        ]
    )
    metrics: list[str] = Field(default_factory=lambda: ["conversion", "satisfaction"])


class AssignArmRequest(BaseModel):
    user_id: str
    session_id: str = ""


class RecordMetricRequest(BaseModel):
    arm_name: str
    user_id: str
    session_id: str = ""
    metric_name: str
    metric_value: float


# ── CRUD 端点 ──

@router.post("")
async def create_experiment(request: CreateExperimentRequest) -> dict[str, Any]:
    """创建实验"""
    if request.arms:
        traffic_sum = sum(float(a.get("traffic_percent", 0)) for a in request.arms)
        if abs(traffic_sum - 100.0) > 0.01:
            raise HTTPException(status_code=400, detail=f"流量总和须为 100%，当前 {traffic_sum}%")
    exp = ab_test.create_experiment(
        name=request.name,
        description=request.description,
        arms=request.arms,
        metrics=request.metrics,
    )
    return ok({
        "id": exp.id,
        "name": exp.name,
        "status": exp.status.value,
        "arms": [
            {
                "name": a.name,
                "traffic_percent": a.traffic_percent,
                "is_control": a.is_control,
                "config": a.config,
            }
            for a in exp.arms
        ],
        "metrics": exp.metrics,
        "created_at": exp.created_at,
        "description": exp.description,
    })


@router.get("")
async def list_experiments(
    status: str | None = Query(None, description="按状态过滤: draft/running/paused/completed"),
) -> dict[str, Any]:
    """列出实验"""
    exp_status = ExperimentStatus(status) if status else None
    exps = ab_test.list_experiments(status=exp_status)
    return ok([
        {
            "id": e.id,
            "name": e.name,
            "status": e.status.value,
            "arms_count": len(e.arms),
            "created_at": e.created_at,
        }
        for e in exps
    ])


@router.get("/{exp_id}")
async def get_experiment(exp_id: str) -> dict[str, Any]:
    """获取实验详情"""
    exp = ab_test._experiments.get(exp_id)
    if not exp:
        raise HTTPException(status_code=404, detail="实验不存在")
    return ok({
        "id": exp.id,
        "name": exp.name,
        "description": exp.description,
        "status": exp.status.value,
        "arms": [
            {
                "name": a.name,
                "config": a.config,
                "traffic_percent": a.traffic_percent,
                "is_control": a.is_control,
            }
            for a in exp.arms
        ],
        "metrics": exp.metrics,
        "created_at": exp.created_at,
        "started_at": exp.started_at,
        "ended_at": exp.ended_at,
        "created_by": exp.created_by,
    })


# ── 生命周期管理 ──

@router.post("/{exp_id}/start")
async def start_experiment(exp_id: str) -> dict[str, Any]:
    """启动实验（仅 draft/paused；会自动暂停其它 running）"""
    if exp_id not in ab_test._experiments:
        raise HTTPException(status_code=404, detail="实验不存在")
    if not ab_test.start(exp_id):
        raise HTTPException(status_code=400, detail="当前状态不可启动（仅草稿/暂停可启动）")
    return ok({"message": "实验已启动"})


@router.post("/{exp_id}/pause")
async def pause_experiment(exp_id: str) -> dict[str, Any]:
    """暂停实验"""
    if exp_id not in ab_test._experiments:
        raise HTTPException(status_code=404, detail="实验不存在")
    if not ab_test.pause(exp_id):
        raise HTTPException(status_code=400, detail="仅运行中的实验可暂停")
    return ok({"message": "实验已暂停"})


@router.post("/{exp_id}/stop")
async def stop_experiment(exp_id: str) -> dict[str, Any]:
    """结束实验"""
    if exp_id not in ab_test._experiments:
        raise HTTPException(status_code=404, detail="实验不存在")
    if not ab_test.stop(exp_id):
        raise HTTPException(status_code=400, detail="当前状态不可结束")
    return ok({"message": "实验已结束"})


# ── 实验运行 ──

@router.post("/{exp_id}/assign")
async def assign_arm(exp_id: str, request: AssignArmRequest) -> dict[str, Any]:
    """为用户分配实验臂"""
    arm = ab_test.assign_arm(exp_id, request.user_id)
    if not arm:
        raise HTTPException(status_code=400, detail="实验不存在或未运行")
    return ok({
        "experiment_id": exp_id,
        "arm_name": arm.name,
        "is_control": arm.is_control,
        "config": arm.config,
    })


@router.post("/{exp_id}/record")
async def record_metric(exp_id: str, request: RecordMetricRequest) -> dict[str, Any]:
    """记录实验指标"""
    exp = ab_test._experiments.get(exp_id)
    if not exp:
        raise HTTPException(status_code=404, detail="实验不存在")
    ab_test.record_metric(
        exp_id=exp_id,
        arm_name=request.arm_name,
        user_id=request.user_id,
        session_id=request.session_id,
        metric_name=request.metric_name,
        metric_value=request.metric_value,
    )
    return ok({"message": "指标已记录"})


@router.get("/{exp_id}/comparison")
async def get_comparison(exp_id: str) -> dict[str, Any]:
    """获取实验对比结果"""
    result = ab_test.get_comparison(exp_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return ok(result)
