from agent.prompt.response_prompt import (RESPONSE_PROMPT)
from agent.state import AgentState
from agent.call_llm import call_model
from agent.utils.messages import append_message
from agent.utils.llm_content import message_content_to_text
from utils.metrics import record_stage
from langsmith import traceable

@traceable(name="response_agent")
async def response_agent(
    state: AgentState
) -> AgentState:

    # ==========================================
    # BUILD PROMPT
    # ==========================================

    prompt = RESPONSE_PROMPT.format(

        user_query=state.user_query,

        validation_result=(
            state.validation_result
            or {}
        ),

        step_results=(
            state.step_results
            or {}
        ),

        error=(
            state.error
            or ""
        ),

        final_response=(
            state.final_response
            or ""
        )
    )

    # ==========================================
    # CALL LLM
    # ==========================================

    with record_stage("model_attempt", operation="response_agent"):
        response = await call_model(
            messages=[
                ("system", prompt),
                ("user", state.user_query),
            ],
            operation="response_agent",
        )

    # ==========================================
    # EXTRACT CONTENT
    # ==========================================

    content = message_content_to_text(
        response.content if hasattr(response, "content") else str(response)
    )

    state.final_response = (
        content
        if content
        else (
            "Sorry, I couldn't generate "
            "a response."
        )
    )

    # ==========================================
    # SAVE ASSISTANT RESPONSE
    # ==========================================

    append_message(
        state=state,
        role="assistant",
        content=state.final_response
    )

    # ==========================================
    # FINISH GRAPH
    # ==========================================

    state.current_agent = "response"

    state.next_agent = None
    state.next_step = None

    return state
