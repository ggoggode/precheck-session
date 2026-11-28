from typing import TypedDict, Optional
from common.schemas import Slots


class AgentState(TypedDict):
    session_id: str         # 요청 추적용 (search/classify/review request_id)    
    user_id: Optional[str]  # 검토를 요청한 사람의 사번 (action 이력에 요청자로 남긴다)
    query: str
    slots: Slots
    answers: dict           # {슬롯: 값}
    missing: list[str]
    questions: list[dict]
    ask_count: int          # 되묻기 횟수 (최대 3회)
    evidences: list[dict]   # search 결과
    labeled: list[dict]     # 검증 라벨 근거
    verdict: dict           
    classify_result: dict   
    review_skipped: bool
    final: dict             # review 결과
    step: str               # asking | ready | done