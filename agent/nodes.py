import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from agent.prompts import load_prompt
from agent.slot_config import REQUIRED, QUESTIONS
from agent.state import AgentState
from common.schemas import Slots, ExtractedSlots

load_dotenv()

llm = ChatOpenAI(model=os.getenv("LLM_MODEL", "gpt-4o-mini"), temperature=0)
extractor = llm.with_structured_output(ExtractedSlots)

SYSTEM = load_prompt("extract")

def extract(state: AgentState) -> AgentState:
    extracted = extractor.invoke([("system", SYSTEM), ("human", state["query"])])
    slots = Slots(**extracted.model_dump()) 

    required = set()
    for issue in slots.issue_type:
        required.update(REQUIRED.get(issue, []))

    missing = [s for s in required if getattr(slots, s) is None]
    questions = [{"slot": s, **QUESTIONS[s]} for s in missing]

    return {**state, "slots": slots, "missing": missing, "questions": questions}