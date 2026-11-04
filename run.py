# TODO: FastAPI /sessions API로 대체
from dotenv import load_dotenv
load_dotenv()

from agent.graph import build_graph

graph = build_graph()
queries = [
       "제휴사 B한테 당첨자 정보 넘기고 B 상품 안내 문자도 보내려고요",
       "상담 녹취 파일 몇 년 보관해야 하나요?",
       "고객 문의 내용을 해외 AI 요약 서비스에 넣어도 되나요?",
   ]

for query in queries:
    result = graph.invoke({"query": query, "slots": None, "missing": [], "questions": []})

    print("=" * 60)
    print("질문:", query)
    print("쟁점:", result["slots"].issue_type)
    print("채워진 슬롯:", {k: v for k, v in result["slots"].model_dump().items() if v})
    print("빈 슬롯:", result["missing"])
    print("되묻기:")
    for q in result["questions"]:
        print(f"  - [{q['slot']}] {q['text']}")