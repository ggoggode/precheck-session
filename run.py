"""터미널에서 되묻기 → 답 → 판정 흐름을 한 번 돌려 본다 (체크포인터는 메모리)."""
from dotenv import load_dotenv
load_dotenv()

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent.graph import build_graph

INIT = {"session_id": "run", "slots": None, "answers": {}, "missing": [], "questions": [],
        "ask_count": 0, "evidences": [], "labeled": [], "classify_result": {}, "verdict": {},
        "review_skipped": False, "final": {}, "step": ""}
config = {"configurable": {"thread_id": "run"}}

graph = build_graph(InMemorySaver())

query = "제휴사 카드사한테 응모자 정보 넘기고 카드 발급 안내 문자도 보내려고요"
graph.invoke({**INIT, "query": query}, config)
s = graph.get_state(config).values

print("=" * 60)
print("질문:", query)
print("쟁점:", s["slots"].issue_type)
print("빈 슬롯:", s["missing"])
for q in s["questions"]:
    print(f"  되묻기 - [{q['slot']}] {q['text']}")

print("=" * 60)
print("답변: counterparty_use=own_use, data_origin=our_member")
graph.invoke(Command(resume={"answers": {"counterparty_use": "own_use", "data_origin": "our_member"}}), config)
s2 = graph.get_state(config).values

print("빈 슬롯:", s2["missing"], "/ step:", s2["step"])
if s2["step"] == "done":
    print("\n[검증 라벨]")
    for e in s2["labeled"]:
        mark = e["article"] or e["source_title"]
        print(f"  {mark} → {e['binding']} {e['warnings']}")
