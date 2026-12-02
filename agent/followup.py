"""판정이 끝난 검토에 담당자가 추가로 묻는 질문(추가 질의응답)에 답한다.

판정 맥락은 세션에서 가져온다. 서버가 재시작돼 세션이 없으면 요청에 담겨 온 맥락(context)을 쓴다.
판정은 바꾸지 않고, 판정을 바꿀 새 사실이 나오면 다시 검토하라고 알린다(needs_rereview).
"""
import logging
import os
from typing import Optional

from pydantic import BaseModel, Field

from agent import tracing
from agent.kb_client import KB_URL, KBError, _client as _kb_client, search as kb_search
from agent.prompts import load_prompt
from common.schemas import Slots

MAX_SESSION_EVIDENCES = 5   # 판정에 쓴 근거 중 앞에서부터
MAX_NEW_EVIDENCES = 3       # 추가 질문으로 새로 찾은 근거
MAX_HISTORY = 5             # 앞선 질의응답은 최근 것만
EVIDENCE_TEXT_LIMIT = 500

BINDING = {
    "law": "mandatory", "decree": "mandatory", "notice": "mandatory",
    "guide": "recommended",
    "qa": "reference", "decision": "reference", "dispute": "reference", "precedent": "reference",
    "internal": "internal",
}


# 요청 바디
class FollowupTurn(BaseModel):
    question: str
    answer: str


class ReviewContext(BaseModel):
    question: str
    verdict: Optional[str] = None
    issues: list[dict] = Field(default_factory=list)   # [{issue, verdict, reason}]
    actions: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)   # 판정에 쓴 근거 id. kb에서 본문을 다시 가져온다


class FollowupBody(BaseModel):
    question: str
    history: list[FollowupTurn] = Field(default_factory=list)
    context: Optional[ReviewContext] = None


# LLM 출력
class FollowupAnswer(BaseModel):
    answer: str = Field(description="담당자에게 하는 답변. 쉬운 존댓말 3~6문장")
    evidence_ids: list[str] = Field(
        default_factory=list, description="답변에 실제로 쓴 근거의 id. 주어진 근거 목록에 있는 것만")
    needs_rereview: bool = Field(
        False, description="질문에 판정을 바꿀 수 있는 새 사실이 있으면 true")
    rereview_reason: Optional[str] = Field(
        None, description="needs_rereview가 true일 때, 어떤 사실 때문인지 한 문장")


SYSTEM = load_prompt("followup")
_log = logging.getLogger("precheck.session.followup")
_answerer = None


def _get_answerer():
    global _answerer
    if _answerer is None:
        model = os.getenv("FOLLOWUP_MODEL")
        if model:
            from langchain_openai import ChatOpenAI
            llm = ChatOpenAI(model=model, temperature=0)
        else:
            from agent.nodes import llm
        _answerer = llm.with_structured_output(FollowupAnswer)
    return _answerer


def context_from_session(state: dict) -> dict | None:
    verdict = state.get("verdict") or {}
    if state.get("step") != "done" or verdict.get("type") != "result":
        return None
    return {
        "question": state.get("query", ""),
        "verdict": verdict.get("verdict"),
        "issues": verdict.get("per_issue", []),
        "actions": [a.get("text", "") if isinstance(a, dict) else str(a)
                    for a in verdict.get("actions", [])],
        "slots": state["slots"].model_dump() if state.get("slots") else Slots().model_dump(),
        "evidences": list(state.get("labeled", []))[:MAX_SESSION_EVIDENCES],
    }


def fetch_chunk(chunk_id: str) -> dict | None:
    if not KB_URL:
        return None
    try:
        resp = _kb_client.get(f"{KB_URL}/kb/chunks/{chunk_id}")
        if resp.status_code != 200:
            return None
        e = resp.json()
        return {**e, "binding": BINDING.get(e.get("source_type"), "reference")}
    except Exception as e:   # 근거 하나 못 가져와도 답은 한다
        _log.warning("followup chunk fetch failed: chunk_id=%s error=%s", chunk_id, e)
        return None


def context_from_body(ctx: ReviewContext) -> dict:
    """세션이 없을 때. 판정에 쓴 근거는 id로 kb에서 다시 가져온다"""
    evidences = [e for e in (fetch_chunk(i) for i in ctx.evidence_ids[:MAX_SESSION_EVIDENCES]) if e]
    return {**ctx.model_dump(exclude={"evidence_ids"}), "slots": Slots().model_dump(), "evidences": evidences}


def _with_new_evidences(ctx: dict, question: str, request_id: str) -> list[dict]:
    try:
        found = kb_search(f"{ctx['question']}\n{question}", ctx["slots"], request_id=request_id)
    except KBError as e:
        _log.warning("followup search failed: code=%s request_id=%s", e.code, request_id)
        found = []
    seen = {e["chunk_id"] for e in ctx["evidences"]}
    extra = []
    for e in found:
        if e["chunk_id"] in seen:
            continue
        seen.add(e["chunk_id"])
        extra.append({**e, "binding": e.get("binding") or BINDING.get(e["source_type"], "reference")})
        if len(extra) >= MAX_NEW_EVIDENCES:
            break
    return ctx["evidences"] + extra


def _label(e: dict) -> str:
    return " ".join(x for x in (e.get("source_title"), e.get("article") or e.get("section_path")) if x)


def build_prompt(ctx: dict, evidences: list[dict], history: list[FollowupTurn], question: str) -> str:
    lines = [f"[처음 질문]\n{ctx['question']}", f"\n[판정] {ctx.get('verdict') or '없음'}"]
    if ctx.get("issues"):
        lines.append("\n[쟁점별 판정]")
        for i in ctx["issues"]:
            reason = f" - {i['reason']}" if i.get("reason") else ""
            lines.append(f"- {i.get('issue')}: {i.get('verdict')}{reason}")
    if ctx.get("actions"):
        lines.append("\n[진행 조건]")
        lines += [f"{n}. {a}" for n, a in enumerate(ctx["actions"], 1)]
    facts = {k: v for k, v in ctx["slots"].items() if v not in (None, [], "unknown")}
    if facts:
        lines.append("\n[확인된 사실관계]")
        lines += [f"- {k}: {v}" for k, v in facts.items()]
    lines.append("\n[근거]")
    for e in evidences:
        lines.append(f"(id: {e['chunk_id']}) {_label(e)} [{e.get('binding', 'reference')}]\n"
                     f"{(e.get('text') or '')[:EVIDENCE_TEXT_LIMIT]}")
    if history:
        lines.append("\n[앞선 질의응답]")
        for t in history[-MAX_HISTORY:]:
            lines.append(f"Q: {t.question}\nA: {t.answer}")
    lines.append(f"\n[담당자의 추가 질문]\n{question}")
    return "\n".join(lines)


def answer(ctx: dict, body: FollowupBody, request_id: str = "", user_id: str | None = None) -> dict:
    evidences = _with_new_evidences(ctx, body.question, request_id)
    prompt = build_prompt(ctx, evidences, body.history, body.question)
    config = tracing.run_config("followup", session_id=request_id or None, user_id=user_id)
    out: FollowupAnswer = _get_answerer().invoke([("system", SYSTEM), ("human", prompt)], config=config)

    by_id = {e["chunk_id"]: e for e in evidences}
    used = [by_id[i] for i in dict.fromkeys(out.evidence_ids) if i in by_id]   # 없는 id는 버린다
    if out.needs_rereview:
        used = []   # 다시 검토할 일이면 기존 근거로 설명하지 않는다 (새 쟁점의 근거가 아님)
    return {
        "answer": out.answer.strip(),
        "evidences": [{"chunk_id": e["chunk_id"], "source_title": e.get("source_title", ""),
                       "article": e.get("article"), "binding": e.get("binding", "reference")}
                      for e in used],
        "needs_rereview": out.needs_rereview,
        "rereview_reason": out.rereview_reason if out.needs_rereview else None,
    }