import json
from datetime import datetime
from zoneinfo import ZoneInfo
from langsmith import traceable
from agent.utils.workflow_validation import check_plan
from agent.state import AgentState
from agent.prompt.planner_prompt import PLANNER_PROMPT
from agent.call_llm import call_model
from agent.utils.messages import append_message
from agent.utils.llm_content import message_content_to_text
from utils.metrics import record_stage


def build_chat_history(history):

    return "\n".join(
        f"{msg.get('role', 'unknown')}: "
        f"{msg.get('content', '')}"
        for msg in history
    )


@traceable(name="planner_agent")
async def planner_agent(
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

    prompt = PLANNER_PROMPT.format(
        current_datetime=current_datetime.isoformat(),
        timezone="Asia/Kolkata",
        conversation_history=build_chat_history(
            state.conversation_history
        ),
        plan_history=state.plan_history,
        user_feedback=state.user_feedback or ""
    )

    # ==========================================
    # CALL LLM
    # ==========================================

    
    response = await call_model(
            messages=[
                ("system", prompt),
                ("user", state.user_query),
            ],
            operation="general_planner",
        )

    content = message_content_to_text(response.content)

    # Remove accidental code fences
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
        check_plan(result)

    except Exception as e:

        state.error = (
            f"Planner JSON Parse Error: {e}"
        )

        state.final_response = (
            "I couldn't understand your request. "
            "Could you please say that again?"
        )

        append_message(
            state,
            "assistant",
            state.final_response
        )

        state.next_agent = None

        return state

    # ==========================================
    # SAVE PLANNER RESULT
    # ==========================================

    state.plan = result

    state.goal = result.get(
        "goal",
        state.user_query
    )

    state.selected_planner = result.get(
        "selected_planner"
    )

    state.pending_question = result.get(
        "pending_question"
    )

    state.final_response = result.get(
        "final_response"
    )

    state.current_agent = "planner"

    # ==========================================
    # VALIDATE ROUTING
    # ==========================================

    next_agent = result.get("next_agent")

    allowed_agents = {
        None,
        "calendar_planner",
        "notion_planner"
    }

    if next_agent not in allowed_agents:

        state.error = (
            f"Invalid planner route: {next_agent}"
        )

        state.final_response = (
            "I couldn't determine how to handle "
            "that request."
        )

        append_message(
            state,
            "assistant",
            state.final_response
        )

        state.next_agent = None

        return state

    # ==========================================
    # CALENDAR
    # ==========================================

    if state.selected_planner == "calendar":

        state.next_agent = "calendar_planner"

        return state

    # ==========================================
    # NOTION
    # ==========================================

    if state.selected_planner == "notion":

        state.next_agent = "notion_planner"

        return state

    # ==========================================
    # UNCLEAR REQUEST
    # ==========================================

    if state.pending_question:

        state.final_response = (
            state.pending_question
        )

        append_message(
            state,
            "assistant",
            state.final_response
        )

        state.next_agent = None

        return state

    # ==========================================
    # GENERAL CONVERSATION
    # ==========================================

    if state.final_response:

        append_message(
            state,
            "assistant",
            state.final_response
        )

        state.next_agent = None

        return state

    # ==========================================
    # FALLBACK
    # ==========================================

    state.error = (
        "Planner returned no valid action."
    )

    state.final_response = (
        "I couldn't determine what you want me to do."
    )

    append_message(
        state,
        "assistant",
        state.final_response
    )

    state.next_agent = None

    return state
