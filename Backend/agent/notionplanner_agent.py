import json
from datetime import datetime
from zoneinfo import ZoneInfo
from langsmith import traceable
from agent.state import AgentState
from agent.prompt.notionplanner_prompt import NOTIONPLANNER_PROMPT
from tools.notiontool_registry import (
    TOOLS,
    get_tool_descriptions,
)
from agent.call_llm import call_model
from agent.utils.workflow_validation import check_plan
from agent.utils.messages import append_message
from agent.utils.llm_content import message_content_to_text
from utils.metrics import record_stage


def build_chat_history(history):

    return "\n".join(
        f"{msg['role']}: {msg['content']}"
        for msg in history
    )


@traceable(name="notion_planner_agent")
async def notion_planner_agent(
    state: AgentState
):

    # ==========================================
    # CURRENT DATETIME
    # ==========================================

    current_datetime = datetime.now(
        ZoneInfo("Asia/Kolkata")
    )

    # ==========================================
    # BUILD PROMPT
    # ==========================================

    prompt = NOTIONPLANNER_PROMPT.format(
        tool_descriptions=get_tool_descriptions(),

        plan_history=state.plan_history,

        user_feedback=state.user_feedback or "",

        current_datetime=current_datetime.isoformat(),

        timezone="Asia/Kolkata",

        conversation_history=build_chat_history(
            state.conversation_history
        ),

        context=state.context,

        validation_result=(
            state.validation_result
            or {}
        )
    )

    # ==========================================
    # CALL LLM
    # ==========================================

   
    response = await call_model(
            messages=[
                ("system", prompt),
                ("user", state.user_query),
            ],
            operation="notion_planner",
        )

    content = message_content_to_text(response.content)

    # ==========================================
    # CLEAN JSON
    # ==========================================

    if content.startswith("```json"):

        content = (
            content
            .replace("```json", "")
            .replace("```", "")
            .strip()
        )

    elif content.startswith("```"):

        content = (
            content
            .replace("```", "")
            .strip()
        )

    # ==========================================
    # PARSE JSON
    # ==========================================

    try:

        result = json.loads(content)
        check_plan(result,TOOLS
        )

    except Exception as e:

        state.error = (
            f"Notion Planner JSON Parse Error: {e}"
        )

        state.final_response = (
            "I couldn't understand the Notion request."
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

    state.current_workflow_step = 0

    state.current_agent = "notion_planner"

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
    # COMPLETE WORKFLOW REQUIRED
    # ==========================================

    if not state.workflow:

        state.error = (
            "Notion Planner returned no workflow "
            "and no clarification question."
        )

        state.final_response = (
            "I couldn't determine the Notion workflow "
            "for this request."
        )

        append_message(
            state,
            "assistant",
            state.final_response
        )

        state.next_agent = None

        return state

    # ==========================================
    # EXECUTE WORKFLOW
    # ==========================================

    state.next_agent = "notion_executor"

    return state
