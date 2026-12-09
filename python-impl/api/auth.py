"""
JWT 认证 + RBAC

角色：
- admin：全部权限（用户管理、系统配置、审计查看）
- agent：客服坐席（可查看工单、调用工具、处理会话）
- user：普通用户（仅自己的会话）
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

import bcrypt
from jose import JWTError, jwt

_LOGIN_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{2,31}$")

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-me-in-production")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

_USERS_PATH = Path(__file__).resolve().parent.parent / "data" / "users.json"


class Role(str, Enum):
    ADMIN = "admin"
    AGENT = "agent"
    USER = "user"


ROLE_HIERARCHY = {
    Role.ADMIN: 3,
    Role.AGENT: 2,
    Role.USER: 1,
}

ROLE_PERMISSIONS: dict[Role, list[str]] = {
    Role.ADMIN: ["会话处理", "知识库管理", "工具调用", "系统设置", "审计查看", "用户管理"],
    Role.AGENT: ["会话处理", "知识库只读", "工具调用", "工单处理"],
    Role.USER: ["自己的会话"],
}


class UserInfo:
    """用户信息"""

    def __init__(self, user_id: str, role: Role, username: str = "", login_name: str = ""):
        self.user_id = user_id
        self.role = role
        self.username = username
        self.login_name = login_name or user_id

    def has_role(self, required: Role) -> bool:
        return ROLE_HIERARCHY.get(self.role, 0) >= ROLE_HIERARCHY.get(required, 0)

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "role": self.role.value,
            "username": self.username,
            "login_name": self.login_name,
            "permissions": ROLE_PERMISSIONS.get(self.role, []),
        }


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: str, role: Role, username: str = "", expires_minutes: int | None = None) -> str:
    expire = datetime.utcnow() + timedelta(minutes=expires_minutes or EXPIRE_MINUTES)
    payload = {
        "sub": user_id,
        "role": role.value,
        "username": username,
        "exp": expire,
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> UserInfo | None:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub", "")
        role_str: str = payload.get("role", "user")
        username: str = payload.get("username", "")
        if not user_id:
            return None
        try:
            role = Role(role_str)
        except ValueError:
            role = Role.USER
        return UserInfo(user_id=user_id, role=role, username=username, login_name=user_id)
    except JWTError:
        return None


def _now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


class UserStore:
    """用户存储：内存 + data/users.json 持久化"""

    def __init__(self, path: Path | None = None):
        self._path = path or _USERS_PATH
        self._users: dict[str, dict[str, Any]] = {}
        self._load_or_seed()

    def _load_or_seed(self) -> None:
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                users = raw.get("users") or {}
                for login, row in users.items():
                    role_val = row.get("role", "user")
                    try:
                        role = Role(role_val)
                    except ValueError:
                        role = Role.USER
                    self._users[login] = {
                        "user_id": row.get("user_id") or login,
                        "username": row.get("username") or login,
                        "password_hash": row["password_hash"],
                        "role": role,
                        "created_at": row.get("created_at") or _now_iso(),
                        "updated_at": row.get("updated_at") or _now_iso(),
                    }
                if self._users:
                    return
            except Exception:
                pass
        self._seed_default_users()
        self._persist()

    def _seed_default_users(self) -> None:
        now = _now_iso()
        self._users = {
            "admin": {
                "user_id": "admin",
                "username": "系统管理员",
                "password_hash": hash_password("admin123"),
                "role": Role.ADMIN,
                "created_at": now,
                "updated_at": now,
            },
            "agent001": {
                "user_id": "agent001",
                "username": "客服小李",
                "password_hash": hash_password("agent123"),
                "role": Role.AGENT,
                "created_at": now,
                "updated_at": now,
            },
        }

    def _persist(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "users": {
                login: {
                    "user_id": row["user_id"],
                    "username": row["username"],
                    "password_hash": row["password_hash"],
                    "role": row["role"].value if isinstance(row["role"], Role) else row["role"],
                    "created_at": row.get("created_at"),
                    "updated_at": row.get("updated_at"),
                }
                for login, row in self._users.items()
            }
        }
        self._path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _find_login_by_user_id(self, user_id: str) -> str | None:
        for login, row in self._users.items():
            if row["user_id"] == user_id:
                return login
        if user_id in self._users:
            return user_id
        return None

    def _row_to_info(self, login: str, row: dict[str, Any]) -> UserInfo:
        role = row["role"] if isinstance(row["role"], Role) else Role(row["role"])
        return UserInfo(
            user_id=row["user_id"],
            role=role,
            username=row["username"],
            login_name=login,
        )

    def authenticate(self, username: str, password: str) -> UserInfo | None:
        user = self._users.get(username)
        if not user:
            return None
        if not verify_password(password, user["password_hash"]):
            return None
        return self._row_to_info(username, user)

    def get_profile(self, user_id: str) -> dict[str, Any] | None:
        login = self._find_login_by_user_id(user_id)
        if not login:
            return None
        row = self._users[login]
        info = self._row_to_info(login, row)
        data = info.to_dict()
        data["created_at"] = row.get("created_at")
        data["updated_at"] = row.get("updated_at")
        return data

    def update_profile(self, user_id: str, username: str) -> dict[str, Any]:
        login = self._find_login_by_user_id(user_id)
        if not login:
            raise ValueError("用户不存在")
        name = (username or "").strip()
        if not name:
            raise ValueError("显示名称不能为空")
        if len(name) > 32:
            raise ValueError("显示名称最多 32 个字符")
        self._users[login]["username"] = name
        self._users[login]["updated_at"] = _now_iso()
        self._persist()
        profile = self.get_profile(user_id)
        assert profile is not None
        return profile

    def change_password(self, user_id: str, old_password: str, new_password: str) -> None:
        login = self._find_login_by_user_id(user_id)
        if not login:
            raise ValueError("用户不存在")
        row = self._users[login]
        if not verify_password(old_password, row["password_hash"]):
            raise ValueError("原密码错误")
        if len(new_password) < 6:
            raise ValueError("新密码至少 6 位")
        if len(new_password) > 72:
            raise ValueError("新密码过长")
        if old_password == new_password:
            raise ValueError("新密码不能与原密码相同")
        row["password_hash"] = hash_password(new_password)
        row["updated_at"] = _now_iso()
        self._persist()

    @staticmethod
    def validate_login_name(login: str) -> str | None:
        """校验登录名，合法返回 None，否则返回错误文案"""
        name = (login or "").strip()
        if not name:
            return "登录名不能为空"
        if not _LOGIN_NAME_RE.match(name):
            return "登录名需以字母开头，3-32 位，仅含字母/数字/下划线"
        reserved = {"admin", "root", "system", "api", "null", "undefined"}
        if name.lower() in reserved:
            return "该登录名不可用"
        return None

    @staticmethod
    def validate_password(password: str) -> str | None:
        if not password:
            return "密码不能为空"
        if len(password) < 6:
            return "密码至少 6 位"
        if len(password) > 72:
            return "密码过长"
        return None

    def create_user(
        self,
        username: str,
        password: str,
        role: Role = Role.USER,
        display_name: str | None = None,
    ) -> UserInfo | None:
        err = self.validate_login_name(username)
        if err:
            raise ValueError(err)
        err = self.validate_password(password)
        if err:
            raise ValueError(err)
        if username in self._users:
            return None
        disp = (display_name or "").strip() or username
        if len(disp) > 32:
            raise ValueError("显示名称最多 32 个字符")
        now = _now_iso()
        user = {
            "user_id": username,
            "username": disp,
            "password_hash": hash_password(password),
            "role": role,
            "created_at": now,
            "updated_at": now,
        }
        self._users[username] = user
        self._persist()
        return self._row_to_info(username, user)

    def register(self, login_name: str, password: str, display_name: str | None = None) -> UserInfo:
        """公开注册：固定普通用户角色"""
        created = self.create_user(login_name, password, Role.USER, display_name=display_name)
        if not created:
            raise ValueError("登录名已存在")
        return created


user_store = UserStore()
