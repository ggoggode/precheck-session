"""검토 그래프.

extract → (빈 조건이 있으면) ask ⇄ apply → search → validate → classify → judge

빈 조건을 되물을 때는 ask 노드에서 interrupt()로 멈춘다. 상태는 체크포인터에 세션 id(thread_id)로 남으므로,
답이 오면 Command(resume=답)으로 같은 자리에서 이어 가고, 서버가 재시작돼도 이어 갈 수 있다.
"""
import os
import sqlite3

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from agent.nodes import apply_answers, classify, extract, judge, search, validate
from agent.state import AgentState

MAX_ASKS = 3   # 되묻기 최대 횟수


def route(state: AgentState) -> str:
    if state["missing"] and state.get("ask_count", 0) < MAX_ASKS:
        return "ask"       # 빈 조건이 있으면 되묻는다
    return "search"


def ask(state: AgentState) -> AgentState:
    """되묻기. 사용자 답이 올 때까지 멈춘다. 다시 시작하면 interrupt가 {"answers": {...}}를 돌려준다
    (빈 dict를 그대로 resume 값으로 쓰면 LangGraph가 '인터럽트별 값' 형식으로 읽어 다시 멈추므로 한 번 감싼다)"""
    resumed = interrupt({"questions": state["questions"]})
    answers = resumed.get("answers") if isinstance(resumed, dict) else None
    return {**state, "answers": answers or {}}


def build_graph(checkpointer: BaseCheckpointSaver):
    g = StateGraph(AgentState)
    g.add_node("extract", extract)
    g.add_node("ask", ask)
    g.add_node("apply", apply_answers)
    g.add_node("search", search)
    g.add_node("validate", validate)
    g.add_node("classify", classify)
    g.add_node("judge", judge)

    g.add_edge(START, "extract")
    g.add_conditional_edges("extract", route, {"ask": "ask", "search": "search"})
    g.add_edge("ask", "apply")
    g.add_conditional_edges("apply", route, {"ask": "ask", "search": "search"})
    g.add_edge("search", "validate")
    g.add_edge("validate", "classify")
    g.add_edge("classify", "judge")
    g.add_edge("judge", END)
    return g.compile(checkpointer=checkpointer)


def sqlite_checkpointer(path: str | None = None) -> BaseCheckpointSaver:
    """세션 상태를 남길 SQLite 체크포인터. 운영에서는 Postgres 체크포인터로 바꾼다"""
    from langgraph.checkpoint.sqlite import SqliteSaver

    path = path or os.getenv("SESSION_DB_PATH", "sessions.sqlite3")
    conn = sqlite3.connect(path, check_same_thread=False)   # FastAPI 스레드풀에서 같이 쓴다 (SqliteSaver가 잠금)
    # 상태에 들어가는 Slots(pydantic)를 체크포인트에서 다시 읽을 수 있게 허용 목록에 넣는다
    serde = JsonPlusSerializer(allowed_msgpack_modules=[("common.schemas", "Slots")])
    saver = SqliteSaver(conn, serde=serde)
    saver.setup()
    return saver
