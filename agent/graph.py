from langgraph.graph import StateGraph, END
from agent.state import AgentState
from agent.nodes import extract, apply_answers, search, validate, classify, judge


def route(state: AgentState) -> str:
    if state["missing"] and state.get("ask_count", 0) < 3:
        return "wait"      # 빈 슬롯 있으면 멈추고 사용자 답 기다림
    return "search"


def _add_pipeline(g: StateGraph):
    g.add_node("search", search)
    g.add_node("validate", validate)
    g.add_node("classify", classify)
    g.add_node("judge", judge)
    g.add_edge("search", "validate")
    g.add_edge("validate", "classify")
    g.add_edge("classify", "judge")
    g.add_edge("judge", END)


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("extract", extract)
    g.set_entry_point("extract")
    g.add_conditional_edges("extract", route, {"wait": END, "search": "search"})
    _add_pipeline(g)
    return g.compile()


def build_answer_graph():
    g = StateGraph(AgentState)
    g.add_node("apply", apply_answers)
    g.set_entry_point("apply")
    g.add_conditional_edges("apply", route, {"wait": END, "search": "search"})
    _add_pipeline(g)
    return g.compile()