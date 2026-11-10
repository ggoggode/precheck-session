from dotenv import load_dotenv
load_dotenv()

from agent.graph import build_graph, build_answer_graph

INIT = {"slots": None, "answers": {}, "missing": [], "questions": [],
        "ask_count": 0, "evidences": [], "labeled": [], "verdict": {}, "final": {}, "step": ""}

graph = build_graph()
answer_graph = build_answer_graph()

query = "제휴사 카드사한테 응모자 정보 넘기고 카드 발급 안내 문자도 보내려고요"
s = graph.invoke({**INIT, "query": query})

print("=" * 60)
print("질문:", query)
print("쟁점:", s["slots"].issue_type)
print("빈 슬롯:", s["missing"])
for q in s["questions"]:
    print(f"  되묻기 - [{q['slot']}] {q['text']}")

print("=" * 60)
print("답변: counterparty_use=own_use, data_origin=our_member")
s2 = answer_graph.invoke({**s, "answers": {"counterparty_use": "own_use", "data_origin": "our_member"}})

print("빈 슬롯:", s2["missing"], "/ step:", s2["step"])
if s2["step"] == "done":
    print("\n[검증 라벨]")
    for e in s2["labeled"]:
        mark = e["article"] or e["source_title"]
        print(f"  {mark} → {e['binding']} {e['warnings']}")