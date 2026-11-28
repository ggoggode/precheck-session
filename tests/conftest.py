import os
import tempfile

# 테스트가 저장소 폴더에 sessions.sqlite3를 만들지 않게 임시 파일을 쓴다 (api를 import하기 전에)
os.environ.setdefault("SESSION_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="precheck-session-"), "sessions.sqlite3"))
os.environ.setdefault("OPENAI_API_KEY", "test")


def login_cookies(sub: str = "KK0001", role: str = "manager") -> dict:
    """action이 발급하는 것과 같은 로그인 쿠키 (테스트용)."""
    from agent.auth import AUTH_COOKIE_NAME, issue_token
    return {AUTH_COOKIE_NAME: issue_token(sub, role)}
