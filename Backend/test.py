import json
from datetime import datetime
from zoneinfo import ZoneInfo

from agent.state import AgentState
from agent.prompt.notionplanner_prompt import NOTIONPLANNER_PROMPT
from tools.notiontool_registry import get_tool_descriptions
from agent.call_llm import llm


def build_chat_history(history):
    return "\n".join(
        f"{msg['role']}: {msg['content']}"
        for msg in history
    )


def main():
    # --------------------------------------------------
    # TEST QUERY
    # --------------------------------------------------
    user_query = (
        'Find my Notion database called "Companies I have applied". '
        'If there are multiple results, choose the exact title match. '
        'Open the database and tell me which companies are currently listed. '
        'Do not modify anything.'
    )

    # --------------------------------------------------
    # MINIMAL STATE NEEDED BY NOTION PLANNER
    # --------------------------------------------------
    state = AgentState(
        user_query=user_query,
        conversation_history=[],
        plan_history=[],
        user_feedback=None,
        context={},
        validation_result=None,
    )

    current_datetime = datetime.now(
        ZoneInfo("Asia/Kolkata")
    )

    # --------------------------------------------------
    # BUILD THE EXACT SAME PROMPT USED BY THE AGENT
    # --------------------------------------------------
    prompt = NOTIONPLANNER_PROMPT.format(
        tool_descriptions=get_tool_descriptions(),
        current_datetime=current_datetime.isoformat(),
        timezone="Asia/Kolkata",
        conversation_history=build_chat_history(
            state.conversation_history
        ),
        plan_history=state.plan_history,
        user_feedback=state.user_feedback or "",
        context=state.context,
        validation_result=(
            state.validation_result or {}
        ),
    )

    print("Calling the Notion planner model...")

    try:
        response = llm.invoke(
            [
                ("system", prompt),
                ("user", user_query),
            ]
        )

    except Exception as exc:
        print("LLM call failed; error type:", type(exc).__name__)
        raise

    content = response.content

    # --------------------------------------------------
    # TRY THE SAME JSON CLEANUP/PARSE AS THE REAL AGENT
    # --------------------------------------------------
    cleaned_content = content.strip()

    if cleaned_content.startswith("```json"):
        cleaned_content = (
            cleaned_content
            .replace("```json", "")
            .replace("```", "")
            .strip()
        )

    elif cleaned_content.startswith("```"):
        cleaned_content = (
            cleaned_content
            .replace("```", "")
            .strip()
        )

    try:
        result = json.loads(cleaned_content)
        workflow = result.get("workflow", [])
        print("Planner response parsed successfully.")
        print("workflow steps:", len(workflow))
        print("approval_required:", result.get("approval_required"))

    except json.JSONDecodeError as exc:
        print("Planner response was not valid JSON; error type:", type(exc).__name__)


if __name__ == "__main__":
    main()

