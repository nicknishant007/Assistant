from langgraph.graph import (
    StateGraph,
    START,
    END
)

from agent.state import AgentState

from agent.planner_agent import planner_agent

from agent.calplanner_agent import cal_planner_agent

from agent.calexecutor_agent import cal_executor_agent

from agent.notionplanner_agent import notion_planner_agent

from agent.notionexecutor_agent import notion_executor_agent

from agent.validator_agent import validator_agent

from agent.response_agent import response_agent


# ==========================================
# INITIALIZE STATE GRAPH
# ==========================================

builder = StateGraph(AgentState)


# ==========================================
# REGISTER AGENT NODES
# ==========================================

# Main planner

builder.add_node(
    "planner",
    planner_agent
)


# Calendar planner

builder.add_node(
    "calendar_planner",
    cal_planner_agent
)


# Calendar executor

builder.add_node(
    "calendar_executor",
    cal_executor_agent
)


# Notion planner

builder.add_node(
    "notion_planner",
    notion_planner_agent
)


# Notion executor

builder.add_node(
    "notion_executor",
    notion_executor_agent
)


# Workflow validator

builder.add_node(
    "validator",
    validator_agent
)


# Final response generator

builder.add_node(
    "response",
    response_agent
)


# ==========================================
# MAIN PLANNER ROUTER
# ==========================================

def planner_router(
    state: AgentState
) -> str:

    return state.next_agent or "END"


# ==========================================
# CALENDAR PLANNER ROUTER
# ==========================================

def calendar_planner_router(
    state: AgentState
) -> str:

    return state.next_agent or "END"


# ==========================================
# NOTION PLANNER ROUTER
# ==========================================

def notion_planner_router(
    state: AgentState
) -> str:

    return state.next_agent or "END"


# ==========================================
# CALENDAR EXECUTOR ROUTER
# ==========================================

def calendar_executor_router(
    state: AgentState
) -> str:

    # Route replanning requests through
    # the validator for retry safety.

    if state.next_agent == "planner":

        return "validator"

    return state.next_agent or "END"


# ==========================================
# NOTION EXECUTOR ROUTER
# ==========================================

def notion_executor_router(
    state: AgentState
) -> str:

    # Route replanning requests through
    # the validator for retry safety.

    if state.next_agent == "planner":

        return "validator"

    return state.next_agent or "END"


# ==========================================
# VALIDATOR ROUTER
# ==========================================

def validator_router(
    state: AgentState
) -> str:

    return state.next_agent or "END"


# ==========================================
# RESPONSE ROUTER
# ==========================================

def response_router(
    state: AgentState
) -> str:

    return state.next_agent or "END"


# ==========================================
# GRAPH ENTRY POINT
# ==========================================

builder.add_edge(
    START,
    "planner"
)


# ==========================================
# MAIN PLANNER CONDITIONAL EDGES
# ==========================================

builder.add_conditional_edges(
    "planner",
    planner_router,
    {
        "calendar_planner": "calendar_planner",

        "notion_planner": "notion_planner",

        "response": "response",

        "END": END
    }
)


# ==========================================
# CALENDAR PLANNER CONDITIONAL EDGES
# ==========================================

builder.add_conditional_edges(
    "calendar_planner",
    calendar_planner_router,
    {
        "calendar_executor": "calendar_executor",

        "response": "response",

        "END": END
    }
)


# ==========================================
# NOTION PLANNER CONDITIONAL EDGES
# ==========================================

builder.add_conditional_edges(
    "notion_planner",
    notion_planner_router,
    {
        "notion_executor": "notion_executor",

        "response": "response",

        "END": END
    }
)


# ==========================================
# CALENDAR EXECUTOR CONDITIONAL EDGES
# ==========================================

builder.add_conditional_edges(
    "calendar_executor",
    calendar_executor_router,
    {
        # Execute remaining calendar steps.

        "calendar_executor": "calendar_executor",

        # Validate completed or failed workflow.

        "validator": "validator",

        # Generate a response if required.

        "response": "response",

        # Terminate workflow.

        "END": END
    }
)


# ==========================================
# NOTION EXECUTOR CONDITIONAL EDGES
# ==========================================

builder.add_conditional_edges(
    "notion_executor",
    notion_executor_router,
    {
        # Execute remaining Notion steps.

        "notion_executor": "notion_executor",

        # Validate completed or failed workflow.

        "validator": "validator",

        # Generate a response if required.

        "response": "response",

        # Terminate workflow.

        "END": END
    }
)


# ==========================================
# VALIDATOR CONDITIONAL EDGES
# ==========================================

builder.add_conditional_edges(
    "validator",
    validator_router,
    {
        # Safe read-only workflow retry.

        "planner": "planner",

        # Successful validation or exhausted retries.

        "response": "response",

        # Stop unsafe mutation retries.

        "END": END
    }
)


# ==========================================
# RESPONSE CONDITIONAL EDGES
# ==========================================

builder.add_conditional_edges(
    "response",
    response_router,
    {
        "planner": "planner",

        "END": END
    }
)


# ==========================================
# COMPILE LANGGRAPH WORKFLOW
# ==========================================

graph = builder.compile()