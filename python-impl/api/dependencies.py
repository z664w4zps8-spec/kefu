"""
FastAPI 依赖注入 — 认证 / 授权
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from api.auth import decode_access_token, Role, UserInfo

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


async def get_current_user(token: str | None = Depends(oauth2_scheme)) -> UserInfo:
    """解析当前用户（未认证返回 401）"""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未提供认证令牌",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = decode_access_token(token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="令牌无效或已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def get_current_user_optional(token: str | None = Depends(oauth2_scheme)) -> UserInfo | None:
    """可选认证（用于公开接口）"""
    if not token:
        return None
    return decode_access_token(token)


def require_role(required: Role):
    """角色检查依赖工厂"""
    async def _checker(user: UserInfo = Depends(get_current_user)) -> UserInfo:
        if not user.has_role(required):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"需要 {required.value} 角色权限",
            )
        return user
    return _checker


# 快捷依赖
require_admin = require_role(Role.ADMIN)
require_agent = require_role(Role.AGENT)
