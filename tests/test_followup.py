"""추가 질의응답 API 테스트. LLM은 가짜로 바꾸고, KB는 KB_URL이 없을 때 쓰는 샘플 근거를 쓴다"""
import os

os.environ.setdefault("OPENAI_API_KEY", "test")
os.environ["KB_URL"] = ""

import pytest
from fastapi.testclient import TestClient

import api
from tests.conftest import login_cookies
from agent import followup
from common.schemas import Slots


class FakeAnswerer:
    def __init__(self, out: followup.FollowupAnswer):
        self.out = out
        self.prompts: list[str] = []

    def invoke(self, messages):
        self.prompts.append(messages[-1][1])
        return self.out


@pytest.fixture
def fake(monkeypatch):
    f = FakeAnswerer(followup.FollowupAnswer(
        answer="광고 문자에는 (광고) 표시와 수신거부 방법을 넣어야 합니다.",
        evidence_ids=["PIPA:17:1@v2024-03-15", "없는-id"],
        needs_rereview=False,
        rereview_reason="무시돼야 함",
    ))
    monkeypatch.setattr(followup, "_answerer", f)
    return f


def _done_session(sid: str):
    STATES[sid] = {
        **api.INIT, "step": "done", "query": "장바구니 고객에게 쿠폰 문자 보내도 되나요?",
        "slots": Slots(counterparty_name="D문자"),
        "labeled": [{"chunk_id": "PIPA:17:1@v2024-03-15", "text": "제3자 제공 ...", "source_type": "law",
                     "source_title": "개인정보 보호법", "article": "제17조 제1항", "binding": "mandatory"}],
        "verdict": {"type": "result", "verdict": "조건부 가능",
                    "per_issue": [{"issue": "광고성 정보", "verdict": "조건부 가능", "reason": "동의 필요"}],
                    "actions": [{"step": 1, "text": "수신 동의 고객만 발송"}]},
    }


client = TestClient(api.app, cookies=login_cookies())

STATES: dict[str, dict] = {}


class _DictStore:
    def exists(self, sid):
        return sid in STATES

    def state(self, sid):
        return STATES.get(sid)

    def owner(self, sid):
        return None


@pytest.fixture(autouse=True)
def _store(monkeypatch):
    STATES.clear()
    monkeypatch.setattr(api, "store", _DictStore())


def test_answers_from_session(fake):
    _done_session("sess_t1")
    res = client.post("/sessions/sess_t1/followups", json={
        "question": "문자 문구는 어떻게 써야 하나요?",
        "history": [{"question": "이전 질문", "answer": "이전 답"}],
    })
    assert res.status_code == 200
    body = res.json()
    assert body["answer"].startswith("광고 문자")
    assert [e["chunk_id"] for e in body["evidences"]] == ["PIPA:17:1@v2024-03-15"]   # 없는 id는 빠짐
    assert body["needs_rereview"] is False and body["rereview_reason"] is None
    prompt = fake.prompts[0]
    assert "조건부 가능" in prompt and "수신 동의 고객만 발송" in prompt
    assert "D문자" in prompt and "이전 질문" in prompt
    assert "GUIDE:prov-ent" in prompt   # 추가 질문으로 새로 찾은 근거도 들어감


def test_uses_context_when_session_missing(fake, monkeypatch):
    fetched = []

    def fake_fetch(chunk_id):
        fetched.append(chunk_id)
        return None if chunk_id == "없는-근거" else {
            "chunk_id": chunk_id, "text": "정보통신망법 광고 동의", "source_type": "law",
            "source_title": "정보통신망법", "article": "제50조 제1항", "binding": "mandatory"}
    monkeypatch.setattr(followup, "fetch_chunk", fake_fetch)
    res = client.post("/sessions/sess_gone/followups", json={
        "question": "재위탁하면요?",
        "context": {"question": "상담 요약을 외부 AI에 맡겨도 되나요?", "verdict": "불가",
                    "issues": [{"issue": "재위탁", "verdict": "불가"}], "actions": [],
                    "evidence_ids": ["ICNA:50:1", "없는-근거"]},
    })
    assert res.status_code == 200
    assert "불가" in fake.prompts[0]
    assert fetched == ["ICNA:50:1", "없는-근거"]
    assert "(id: ICNA:50:1) 정보통신망법 제50조 제1항" in fake.prompts[0]   # 판정 근거를 다시 가져와 넣음


def test_missing_session_without_context_is_404(fake):
    assert client.post("/sessions/nope/followups", json={"question": "질문"}).status_code == 404


def test_not_judged_yet_is_409(fake):
    STATES["sess_asking"] = {**api.INIT, "step": "asking"}
    assert client.post("/sessions/sess_asking/followups", json={"question": "질문"}).status_code == 409


def test_empty_question_is_422(fake):
    _done_session("sess_t2")
    assert client.post("/sessions/sess_t2/followups", json={"question": "  "}).status_code == 422


def test_rereview_reason_kept_when_flagged(monkeypatch):
    monkeypatch.setattr(followup, "_answerer", FakeAnswerer(followup.FollowupAnswer(
        answer="해외 보관이면 다시 검토해야 합니다.", evidence_ids=["PIPA:17:1@v2024-03-15"], needs_rereview=True,
        rereview_reason="보관 위치가 해외로 바뀜")))
    _done_session("sess_t3")
    body = client.post("/sessions/sess_t3/followups", json={"question": "해외 서버에 두면요?"}).json()
    assert body["needs_rereview"] is True and body["rereview_reason"] == "보관 위치가 해외로 바뀜"
    assert body["evidences"] == []   # 다시 검토할 일이면 기존 근거 배지를 붙이지 않는다


def test_answers_with_session_evidences_when_search_fails(fake, monkeypatch):
    from agent.kb_client import KBError

    def broken(*args, **kwargs):
        raise KBError("TRANSPORT_ERROR", "down")
    monkeypatch.setattr(followup, "kb_search", broken)
    _done_session("sess_t4")
    res = client.post("/sessions/sess_t4/followups", json={"question": "문구는요?"})
    assert res.status_code == 200
    assert "GUIDE:prov-ent" not in fake.prompts[0] and "PIPA:17:1@v2024-03-15" in fake.prompts[0]
