import os
import httpx2
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from agent.prompts import load_prompt
from agent.slot_config import QUESTIONS, compute_missing
from agent.state import AgentState
from agent.kb_client import search as kb_search, classify as kb_classify
from agent.action_client import review as action_review
from agent.registry import load_registry
from agent.slot_guard import normalize as guard_slots
from common.schemas import Slots, ExtractedSlots

load_dotenv()

_http = httpx2.Client(headers={"Accept-Encoding": "identity"})

llm = ChatOpenAI(
    model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
    temperature=0,
    http_client=_http,
)

extractor = llm.with_structured_output(ExtractedSlots)
SYSTEM = load_prompt("extract")

BINDING = {
    "law": "mandatory", "decree": "mandatory", "notice": "mandatory",
    "guide": "recommended",
    "qa": "reference", "decision": "reference", "dispute": "reference", "precedent": "reference",
    "internal": "internal",
}


def _questions_for(missing: list[str]) -> list[dict]:
    return [{"slot": s, **QUESTIONS[s]} for s in missing]


# 추출
def extract(state: AgentState) -> AgentState:
    extracted = extractor.invoke([("system", SYSTEM), ("human", state["query"])])
    slots = Slots(**extracted.model_dump())
    slots, _ = guard_slots(slots, state["query"], load_registry())
    missing = compute_missing(slots)
    return {**state, "slots": slots, "missing": missing,
            "questions": _questions_for(missing),
            "ask_count": state.get("ask_count", 0),
            "step": "asking" if missing else "ready"}


# 되묻기 답 반영
def apply_answers(state: AgentState) -> AgentState:
    slots = state["slots"].model_copy(deep=True)
    for key, value in state.get("answers", {}).items():
        if hasattr(slots, key):
            if isinstance(value, str) and not value.strip():
                value = None  # 직접입력 빈칸은 미응답으로 → 필요 시 다시 되묻기
            setattr(slots, key, value)
    missing = compute_missing(slots)
    return {**state, "slots": slots, "missing": missing,
            "questions": _questions_for(missing),
            "answers": {}, "ask_count": state.get("ask_count", 0) + 1,
            "step": "asking" if missing else "ready"}


# 검색
def search(state: AgentState) -> AgentState:
    evidences = kb_search(
        state["query"],
        state["slots"].model_dump(),
        request_id=state.get("session_id", ""),
    )
    return {**state, "evidences": evidences}


def _article_of(key: str) -> str:
    # "PIPA:26:1" -> "PIPA:26" (조 단위로 자름)
    return ":".join(key.split(":")[:2])


# 시점·구속력 검증
def validate(state: AgentState) -> AgentState:
    amended_map: dict[str, str] = {}
    for e in state["evidences"]:
        if not e.get("article_key"):
            continue
        key = _article_of(e["article_key"])
        amd = e.get("amended_date")
        if amd and amd > amended_map.get(key, ""):
            amended_map[key] = amd

    labeled = []
    seen_cases: set[str] = set()
    for e in state["evidences"]:
        warnings = []
        binding = BINDING.get(e["source_type"], "reference")

        if e.get("decision_date"):
            changed = [art for art in e.get("cited_articles", [])
                       if (amd := amended_map.get(_article_of(art))) and e["decision_date"] < amd]
            case = ":".join(e["chunk_id"].split("@")[0].split(":")[:2])  # PREC:2016do13263:r05 -> PREC:2016do13263
            if changed and case not in seen_cases:
                seen_cases.add(case)
                warnings.append(f"이 판례({e['decision_date']}) 이후 {', '.join(changed)} 개정됨, 재확인 필요")

        if e["status"] == "repealed":
            warnings.append("폐지된 조문")
        elif e["status"] == "pending":
            warnings.append(f"{e.get('effective_date')} 시행 예정")
        elif e["status"] == "superseded":
            warnings.append("대체된 구판 문서")

        labeled.append({**e, "binding": binding, "warnings": warnings,
                        "is_valid": e["status"] == "current"})
    return {**state, "labeled": labeled, "step": "validated"}


# 처리 유형 판정 (classify)
def classify(state: AgentState) -> AgentState:
    result = kb_classify(
        state["query"],
        state["slots"].model_dump(),
        state["labeled"],
        request_id=state.get("session_id", ""),
    )
    return {**state, "classify_result": result, "step": "classified"}


# 사내 현황 대조·최종 판정 (/review)
def judge(state: AgentState) -> AgentState:
    verdict = action_review(
        state.get("session_id", ""),
        state["query"],
        state["slots"].model_dump(),
        state.get("classify_result", {}),
        state["labeled"],
    )
    return {**state, "verdict": verdict or {},
            "review_skipped": verdict is None, "step": "done"}