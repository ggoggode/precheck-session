from typing import TypedDict
from common.schemas import Slots

class AgentState(TypedDict):
    query: str
    slots: Slots
    missing: list[str]
    questions: list[dict]