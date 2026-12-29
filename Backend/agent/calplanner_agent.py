import json
from datetime import datetime
from zoneinfo import ZoneInfo
from tools.caltool_registry import (
    TOOLS,
    get_tool_descriptions,
)
from agent.utils.workflow_validation import check_plan
from agent.state import AgentState
from agent.prompt.calplanner_prompt import CALPLANNER_PROMPT
from agent.call_llm import call_model
from agent.utils.messages import append_message
from agent.utils.llm_content import message_content_to_text
from utils.metrics import record_stage
from langsmith import traceable

def build_chat_history(history):

    return "\n".join(
        f"{msg['role']}: {msg['content']}"
        for msg in history
    )


@traceable(name="cal_planner_agent")
async def cal_planner_agent(
    state: AgentState
):

    current_datetime = datetime.now(
        ZoneInfo("Asia/Kolkata")
    )

    prompt = CALPLANNER_PROMPT.format(
        tool_descriptions=get_tool_descriptions(),
        plan_history=state.plan_history,
        user_feedback=state.user_feedback or "",
        current_datetime=current_datetime.isoformat(),
        timezone="Asia/Kolkata",
        conversation_history=build_chat_history(
            state.conversation_history
        )
    )

    
    response = await call_model(
            messages=[
                ("system", prompt),
                ("user", state.user_query),
            ],
            operation="calendar_planner",
        )

    content = message_content_to_text(response.content)

    if content.startswith("```json"):

        content = (
            content
            .replace("```json", "")
            .replace("```", "")
            .strip()
        )

    try:

        result = json.loads(content)
        check_plan(result,TOOLS)

    except Exception as e:

        state.error = (
            f"Planner JSON Parse Error: {e}"
        )

        state.final_response = (
            "I couldn't understand the request."
        )

        append_message(
            state,
            "assistant",
            state.final_response
        )

        state.next_agent = None

        return state

    # ==========================================
    # SAVE PLAN
    # ==========================================

    state.plan = result

    state.workflow = result.get(
        "workflow",
        []
    )

    state.approval_required = result.get(
        "approval_required",
        False
    )

    state.current_workflow_step = 0

    state.current_agent = "calendar_planner"

    # ==========================================
    # CLARIFICATION QUESTION
    # ==========================================

    if result.get("pending_question"):

        state.pending_question = (
            result["pending_question"]
        )

        append_message(
            state,
            "assistant",
            state.pending_question
        )

        state.next_agent = None

        return state

    # ==========================================
    # APPROVAL REQUEST
    # ==========================================

    if result.get("approval_message"):

        state.approval_message = (
            result["approval_message"]
        )

        append_message(
            state,
            "assistant",
            state.approval_message
        )

        state.next_agent = None

        return state

    # ==========================================
    # GENERAL CONVERSATION
    # ==========================================

    if not state.workflow:

        state.goal = result.get(
            "goal",
            state.user_query
        )

        state.next_agent = "response"

        return state

    # ==========================================
    # EXECUTE WORKFLOW
    # ==========================================

    state.next_agent = "calendar_executor"

    return state
