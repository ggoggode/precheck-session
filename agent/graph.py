from langgraph.graph import StateGraph, END
from agent.state import AgentState
from agent.nodes import extract

def build_graph():
    g = StateGraph(AgentState)
    # TODO: ask / search / validate / classify / review 노드 추가, 분기 연결
    g.add_node("extract", extract)
    g.set_entry_point("extract")
    g.add_edge("extract", END)
    return g.compile()