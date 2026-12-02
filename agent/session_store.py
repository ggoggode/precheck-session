"""세션 저장소. 그래프 상태는 체크포인터(thread_id = 세션 id)에, 만든 세션 목록은 같은 SQLite 파일의 표에 둔다."""
import sqlite3
import threading
from datetime import datetime, timezone

from langgraph.types import Command

from agent import tracing


class SessionStore:
    def __init__(self, graph, db_path: str):
        self.graph = graph
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute("CREATE TABLE IF NOT EXISTS precheck_sessions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
            cols = {row[1] for row in self._conn.execute("PRAGMA table_info(precheck_sessions)")}
            if "owner" not in cols:  # 로그인 전에 만든 파일에는 owner 열이 없다
                self._conn.execute("ALTER TABLE precheck_sessions ADD COLUMN owner TEXT")
            self._conn.commit()

    @staticmethod
    def _config(sid: str) -> dict:
        return {"configurable": {"thread_id": sid}}

    def create(self, sid: str, owner: str | None = None) -> None:
        with self._lock:
            self._conn.execute("INSERT INTO precheck_sessions (id, created_at, owner) VALUES (?, ?, ?)",
                               (sid, datetime.now(timezone.utc).isoformat(), owner))
            self._conn.commit()

    def owner(self, sid: str) -> str | None:
        """세션을 만든 사람의 사번. 로그인 전에 만든 세션이면 None"""
        with self._lock:
            row = self._conn.execute("SELECT owner FROM precheck_sessions WHERE id = ?", (sid,)).fetchone()
        return row[0] if row else None

    def exists(self, sid: str) -> bool:
        with self._lock:
            return self._conn.execute("SELECT 1 FROM precheck_sessions WHERE id = ?", (sid,)).fetchone() is not None

    def state(self, sid: str) -> dict | None:
        """마지막으로 저장된 그래프 상태. 아직 질문을 받기 전이면 None"""
        values = self.graph.get_state(self._config(sid)).values
        return dict(values) if values else None

    def waiting_answers(self, sid: str) -> bool:
        """되묻기에서 멈춰 답을 기다리는 중인지"""
        return bool(self.graph.get_state(self._config(sid)).interrupts)

    def _run_config(self, sid: str, name: str, user_id: str | None) -> dict:
        """그래프 실행용 config: 체크포인터 thread_id + 추적 설정(켜져 있을 때)"""
        return {**self._config(sid), **tracing.run_config(name, session_id=sid, user_id=user_id)}

    def start(self, sid: str, initial: dict) -> dict:
        self.graph.invoke(initial, self._run_config(sid, "review", initial.get("user_id")))
        return self.state(sid)

    def resume(self, sid: str, answers: dict) -> dict:
        user_id = (self.state(sid) or {}).get("user_id")
        self.graph.invoke(Command(resume={"answers": answers}), self._run_config(sid, "review_resume", user_id))
        return self.state(sid)
