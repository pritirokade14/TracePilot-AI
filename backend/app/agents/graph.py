from langgraph.graph import END, START, StateGraph

from app.agents.log_analyst import log_analyst
from app.agents.root_cause_analyst import root_cause_analyst
from app.agents.state import InvestigationState


def build_investigation_graph():
    """Build and compile the TracePilot investigation graph."""

    workflow = StateGraph(InvestigationState)

    # Register investigation agents.
    workflow.add_node("log_analyst", log_analyst)
    workflow.add_node("root_cause_analyst", root_cause_analyst)

    # Execute agents sequentially.
    workflow.add_edge(START, "log_analyst")
    workflow.add_edge("log_analyst", "root_cause_analyst")
    workflow.add_edge("root_cause_analyst", END)

    return workflow.compile()


investigation_graph = build_investigation_graph()
