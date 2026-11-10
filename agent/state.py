from typing import TypedDict, Optional
from common.schemas import Slots


class AgentState(TypedDict):
    query: str
    slots: Slots
    answers: dict           # {슬롯: 값}
    missing: list[str]
    questions: list[dict]
    ask_count: int          # 되묻기 횟수 (최대 3회)
    evidences: list[dict]   # search 결과
    labeled: list[dict]     # 검증 라벨 근거
    verdict: dict           # classify 결과
    final: dict             # review 결과
    step: str               # asking | ready | done