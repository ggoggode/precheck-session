"""로그인 확인과 서버 간 호출 헤더.

로그인은 action이 한다(/auth/login). action이 발급한 쿠키의 JWT(HS256, sub=사번, role=역할, exp=만료)를
같은 AUTH_SECRET으로 확인한다.
"""
from __future__ import annotations

import os
import time
from typing import Optional

import jwt

AUTH_SECRET = os.getenv("AUTH_SECRET", "dev-only-auth-secret-change-me-in-production")
AUTH_COOKIE_NAME = os.getenv("AUTH_COOKIE_NAME", "kk_session")
SERVICE_TOKEN = os.getenv("SERVICE_TOKEN", "dev-only-service-token-change-me")

_JWT_ALGO = "HS256"


def issue_token(user_id: str, role: str, hours: int = 12, *, secret: str = AUTH_SECRET) -> str:
    """테스트·도구용. 실제 로그인 토큰은 action이 발급한다."""
    issued = int(time.time())
    payload = {"sub": user_id, "role": role, "iat": issued, "exp": issued + hours * 3600}
    return jwt.encode(payload, secret, algorithm=_JWT_ALGO)


def read_token(token: Optional[str], *, secret: str = AUTH_SECRET) -> Optional[dict]:
    """서명이 맞고 만료되지 않았으면 {"sub", "role", "exp", ...}, 아니면 None."""
    if not token:
        return None
    try:
        return jwt.decode(token, secret, algorithms=[_JWT_ALGO], options={"require": ["sub", "exp"]})
    except jwt.InvalidTokenError:
        return None


def service_headers(actor_id: Optional[str] = None) -> dict[str, str]:
    """action을 부를 때 붙이는 헤더. actor_id = 검토를 요청한 사람의 사번."""
    headers = {"X-Service-Token": SERVICE_TOKEN}
    if actor_id:
        headers["X-Actor-Id"] = actor_id
    return headers
