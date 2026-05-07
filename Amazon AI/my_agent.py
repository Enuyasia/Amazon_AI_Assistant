from typing import TypedDict, Annotated, Literal
from langgraph.graph import StateGraph, END, START
import operator


class AgentState(TypedDict):
    messages: Annotated[list, operator.add]
    next_step: str
    tool_result: str


def agent_node(state: AgentState) -> AgentState:
    
    print("agent thinking...")
    return {"next_step": "tools"}


def tool_node(state: AgentState) -> AgentState:
    print("running tools...")
    return {"tool_result": "done", "next_step": "agent"}


def review_node(state: AgentState) -> AgentState:
    print("reviewing...")
    return {"next_step": "end"}


def summarize_node(state: AgentState) -> AgentState:
    print("summarizing...")
    return {}


def route_after_agent(state: AgentState) -> Literal["tools", "review", "end"]:
    next_step = state.get("next_step", "end")
    if next_step == "tools":
        return "tools"
    elif next_step == "review":
        return "review"
    return "end"


graph = StateGraph(AgentState)

graph.add_node("agent", agent_node)
graph.add_node("tools", tool_node)
graph.add_node("review", review_node)
graph.add_node("summarize", summarize_node)

graph.add_edge(START, "agent")

graph.add_conditional_edges(
    "agent",
    route_after_agent,
    {
        "tools": "tools",
        "review": "review",
        "end": END,
    }
)

graph.add_edge("tools", "agent")
graph.add_edge("review", "summarize")
graph.add_edge("summarize", END)

app = graph.compile()

if __name__ == "__main__":
    result = app.invoke({"messages": ["hello"], "next_step": "", "tool_result": ""})
    print("done:", result)