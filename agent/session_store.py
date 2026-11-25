"""세션 저장소. 그래프 상태는 체크포인터(thread_id = 세션 id)에, 만든 세션 목록은 같은 SQLite 파일의 표에 둔다."""
import sqlite3
import threading
from datetime import datetime, timezone

from langgraph.types import Command


class SessionStore:
    def __init__(self, graph, db_path: str):
        self.graph = graph
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute("CREATE TABLE IF NOT EXISTS precheck_sessions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
            self._conn.commit()

    @staticmethod
    def _config(sid: str) -> dict:
        return {"configurable": {"thread_id": sid}}

    def create(self, sid: str) -> None:
        with self._lock:
            self._conn.execute("INSERT INTO precheck_sessions (id, created_at) VALUES (?, ?)",
                               (sid, datetime.now(timezone.utc).isoformat()))
            self._conn.commit()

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

    def start(self, sid: str, initial: dict) -> dict:
        self.graph.invoke(initial, self._config(sid))
        return self.state(sid)

    def resume(self, sid: str, answers: dict) -> dict:
        self.graph.invoke(Command(resume={"answers": answers}), self._config(sid))
        return self.state(sid)
