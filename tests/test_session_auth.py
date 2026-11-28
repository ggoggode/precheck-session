"""session API 로그인: 쿠키 없거나 틀리면 401, 로그인한 담당자·관리자는 모든 세션을 본다, 만든 사람을 기록한다."""

from fastapi.testclient import TestClient

import api
from agent.auth import AUTH_COOKIE_NAME, issue_token, read_token, service_headers
from tests.conftest import login_cookies


def test_requires_login():
    anon = TestClient(api.app)
    assert anon.post("/sessions").status_code == 401
    assert anon.get("/sessions/sess_x/state").status_code == 401


def test_rejects_tampered_or_expired_cookie():
    token = issue_token("KK1001", "manager")
    head, body, sig = token.split(".")
    bad = TestClient(api.app, cookies={AUTH_COOKIE_NAME: f"{head}.{body}.{sig[::-1]}"})
    assert bad.post("/sessions").status_code == 401
    assert read_token(issue_token("KK1001", "manager", hours=-1)) is None
    assert read_token(token)["sub"] == "KK1001"


def test_team_shares_sessions_and_owner_is_recorded():
    mgr1 = TestClient(api.app, cookies=login_cookies(sub="KK1001", role="manager"))
    mgr2 = TestClient(api.app, cookies=login_cookies(sub="KK1002", role="manager"))
    admin = TestClient(api.app, cookies=login_cookies(sub="KK0001", role="admin"))
    sid = mgr1.post("/sessions").json()["session_id"]
    assert api.store.owner(sid) == "KK1001"
    for c in (mgr1, mgr2, admin):
        assert c.get(f"/sessions/{sid}/state").status_code == 200
    assert mgr2.get("/sessions/sess_none/state").status_code == 404


def test_service_headers_carry_actor():
    h = service_headers("KK1001")
    assert h["X-Actor-Id"] == "KK1001" and h["X-Service-Token"]
    assert "X-Actor-Id" not in service_headers()
