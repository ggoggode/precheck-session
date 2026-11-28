"""되묻기 → 이어서 판정 흐름 테스트. LLM·kb·action 노드는 가짜로 바꾸고, 체크포인터는 실제 SQLite를 쓴다"""
import os

import pytest
from fastapi.testclient import TestClient

import api
from tests.conftest import login_cookies
from agent import graph as graph_mod
from agent.session_store import SessionStore
from common.schemas import Slots


def fake_extract(state):
    # 상대 업체를 모른다고 보고 되묻는다
    slots = Slots()
    return {**state, "slots": slots, "missing": ["counterparty_name"],
            "questions": [{"slot": "counterparty_name", "text": "상대 업체는 어디인가요?"}],
            "ask_count": state.get("ask_count", 0), "step": "asking"}


def fake_apply(state):
    slots = state["slots"].model_copy(deep=True)
    for k, v in state.get("answers", {}).items():
        setattr(slots, k, v)
    missing = [] if slots.counterparty_name else ["counterparty_name"]
    return {**state, "slots": slots, "missing": missing, "answers": {},
            "questions": state["questions"] if missing else [],
            "ask_count": state.get("ask_count", 0) + 1, "step": "asking" if missing else "ready"}


def fake_search(state):
    return {**state, "evidences": [{"chunk_id": "PIPA:17:1"}]}


def fake_validate(state):
    return {**state, "labeled": state["evidences"], "step": "validated"}


def fake_classify(state):
    return {**state, "classify_result": {"issues": []}, "step": "classified"}


def fake_judge(state):
    return {**state, "verdict": {"type": "result", "verdict": "조건부 가능", "for": state["slots"].counterparty_name},
            "review_skipped": False, "step": "done"}


@pytest.fixture
def make_store(monkeypatch, tmp_path):
    for name, fn in [("extract", fake_extract), ("apply_answers", fake_apply), ("search", fake_search),
                     ("validate", fake_validate), ("classify", fake_classify), ("judge", fake_judge)]:
        monkeypatch.setattr(graph_mod, name, fn)
    db = str(tmp_path / "sessions.sqlite3")

    def make():
        # 새로 만들 때마다 서버를 다시 띄운 것과 같다 (같은 SQLite 파일)
        store = SessionStore(graph_mod.build_graph(graph_mod.sqlite_checkpointer(db)), db)
        monkeypatch.setattr(api, "store", store)
        return store
    return make


client = TestClient(api.app, cookies=login_cookies())


def test_ask_then_resume_after_restart(make_store):
    make_store()
    sid = client.post("/sessions").json()["session_id"]
    first = client.post(f"/sessions/{sid}/messages", json={"message": "상담 요약을 외부에 맡겨도 되나요?"}).json()
    assert first["type"] == "question"
    assert first["questions"][0]["slot"] == "counterparty_name"

    make_store()   # 서버 재시작
    assert client.get(f"/sessions/{sid}/state").json()["step"] == "asking"
    done = client.post(f"/sessions/{sid}/answers", json={"answers": {"counterparty_name": "B고객센터"}}).json()
    assert done["type"] == "validated"
    assert done["verdict"]["verdict"] == "조건부 가능"
    assert done["slots"]["counterparty_name"] == "B고객센터"   # Slots가 체크포인트를 거쳐도 그대로


def test_answers_when_not_waiting_is_409(make_store):
    make_store()
    sid = client.post("/sessions").json()["session_id"]
    client.post(f"/sessions/{sid}/messages", json={"message": "질문"})
    client.post(f"/sessions/{sid}/answers", json={"answers": {"counterparty_name": "B고객센터"}})
    assert client.post(f"/sessions/{sid}/answers", json={"answers": {}}).status_code == 409


def test_asks_again_until_max_then_judges(make_store):
    make_store()
    sid = client.post("/sessions").json()["session_id"]
    client.post(f"/sessions/{sid}/messages", json={"message": "질문"})
    for _ in range(graph_mod.MAX_ASKS - 1):   # 빈 답이면 다시 묻는다
        assert client.post(f"/sessions/{sid}/answers", json={"answers": {}}).json()["type"] == "question"
    last = client.post(f"/sessions/{sid}/answers", json={"answers": {}}).json()   # 3번 물었으면 모르는 채로 판정
    assert last["type"] == "validated"


def test_unknown_session_is_404(make_store):
    make_store()
    assert client.post("/sessions/nope/messages", json={"message": "x"}).status_code == 404
    assert client.post("/sessions/nope/answers", json={"answers": {}}).status_code == 404
    assert client.get("/sessions/nope/state").status_code == 404


def test_followup_uses_checkpointed_state(make_store, monkeypatch):
    from agent import followup

    class Fake:
        prompts = []

        def invoke(self, messages):
            Fake.prompts.append(messages[-1][1])
            return followup.FollowupAnswer(answer="답", evidence_ids=[], needs_rereview=False)
    monkeypatch.setattr(followup, "_answerer", Fake())
    monkeypatch.setattr(followup, "kb_search", lambda *a, **k: [])
    make_store()
    sid = client.post("/sessions").json()["session_id"]
    client.post(f"/sessions/{sid}/messages", json={"message": "상담 요약을 외부에 맡겨도 되나요?"})
    client.post(f"/sessions/{sid}/answers", json={"answers": {"counterparty_name": "B고객센터"}})
    make_store()   # 재시작해도 판정 맥락이 남아 있다
    assert client.post(f"/sessions/{sid}/followups", json={"question": "왜요?"}).status_code == 200
    assert "조건부 가능" in Fake.prompts[0] and "B고객센터" in Fake.prompts[0]


def test_fresh_session_has_empty_state(make_store):
    make_store()
    sid = client.post("/sessions").json()["session_id"]
    res = client.get(f"/sessions/{sid}/state")
    assert res.status_code == 200
    assert res.json() == {"session_id": sid, "step": "", "slots": None, "missing": []}


def test_followup_before_review_is_409_even_with_context(make_store):
    make_store()
    sid = client.post("/sessions").json()["session_id"]
    body = {"question": "왜요?", "context": {"question": "처음 질문", "verdict": "조건부 가능"}}
    assert client.post(f"/sessions/{sid}/followups", json=body).status_code == 409   # 질문 전
    client.post(f"/sessions/{sid}/messages", json={"message": "질문"})
    assert client.post(f"/sessions/{sid}/followups", json=body).status_code == 409   # 되묻기 중