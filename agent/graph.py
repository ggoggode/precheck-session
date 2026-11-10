from langgraph.graph import StateGraph, END
from agent.state import AgentState
from agent.nodes import extract, apply_answers, search, validate


def route(state: AgentState) -> str:
    if state["missing"] and state.get("ask_count", 0) < 3:
        return "wait"      # 빈 슬롯 있으면 멈추고 사용자 답 기다림
    return "search"


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("extract", extract)
    g.add_node("search", search)
    g.add_node("validate", validate)
    g.set_entry_point("extract")
    g.add_conditional_edges("extract", route, {"wait": END, "search": "search"})
    g.add_edge("search", "validate")
    g.add_edge("validate", END)
    return g.compile()


def build_answer_graph():
    g = StateGraph(AgentState)
    g.add_node("apply", apply_answers)
    g.add_node("search", search)
    g.add_node("validate", validate)
    g.set_entry_point("apply")
    g.add_conditional_edges("apply", route, {"wait": END, "search": "search"})
    g.add_edge("search", "validate")
    g.add_edge("validate", END)
    return g.compile()