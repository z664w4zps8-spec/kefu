"""
限流 + 熔断

- API 层：slowapi（Redis 滑动窗口）
- LLM 层：pybreaker 熔断器
"""

from __future__ import annotations

import os

from fastapi import Request, HTTPException
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# ─── API 限流 ───

def _rate_limit_key_func(request: Request) -> str:
    """限流 key：优先 user_id，回退到 IP"""
    user_id = request.query_params.get("user_id") or request.headers.get("X-User-Id")
    if user_id:
        return f"user:{user_id}"
    return f"ip:{get_remote_address(request)}"


def rate_limit_exempt() -> bool:
    """设置页 ENABLE_RATE_LIMIT=false 时跳过限流"""
    try:
        from config.settings import RuntimeSettings
        return not RuntimeSettings.is_truthy("ENABLE_RATE_LIMIT")
    except Exception:
        return False


limiter = Limiter(
    key_func=_rate_limit_key_func,
    storage_uri=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
    default_limits=["200/minute"],
    # Redis 故障时降级到内存限流，避免 500（fail-open with limits）
    in_memory_fallback=["200/minute"],
    in_memory_fallback_enabled=True,
    swallow_errors=True,
)


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    """限流异常响应"""
    raise HTTPException(
        status_code=429,
        detail="请求过于频繁，请稍后再试",
        headers={"Retry-After": "60"},
    )


# ─── LLM 熔断器 ───

class CircuitBreakerConfig:
    """熔断器配置"""
    fail_max: int = int(os.getenv("CIRCUIT_BREAKER_FAIL_MAX", "5"))
    reset_timeout: int = int(os.getenv("CIRCUIT_BREAKER_RESET_TIMEOUT", "60"))
    expected_exception: type = Exception


_llm_circuit_breaker = None


def get_llm_circuit_breaker():
    """获取 LLM 熔断器单例"""
    global _llm_circuit_breaker
    if _llm_circuit_breaker is None:
        import pybreaker

        _llm_circuit_breaker = pybreaker.CircuitBreaker(
            fail_max=CircuitBreakerConfig.fail_max,
            reset_timeout=CircuitBreakerConfig.reset_timeout,
            expected_exception=CircuitBreakerConfig.expected_exception,
        )
    return _llm_circuit_breaker


def circuit_breaker_status() -> dict:
    """熔断器状态"""
    cb = get_llm_circuit_breaker()
    return {
        "state": cb.current_state,
        "fail_counter": cb.fail_counter,
        "fail_max": cb.fail_max,
        "reset_timeout": cb.reset_timeout,
    }
