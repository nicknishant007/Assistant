from schemas.chat import ChatResponse
from utils.metrics import record_stage
from agent.state import AgentState
from agent.graph import graph
from services.conversation_service import (
    prepare_chat_turn,
    save_assistant_turn,
)


async def chat_service(
    user_id: str,
    message: str,
    conversation_id: str | None = None,
) -> ChatResponse:
    with record_stage("conversation_prepare"):
        conversation_id, history = await prepare_chat_turn(
            user_id=user_id,
            message=message,
            conversation_id=conversation_id,
            history_limit=50,
        )

    state = AgentState(
        user_id=user_id,
        conversation_id=conversation_id,
        user_query=message,
        conversation_history=history,
    )

    with record_stage("graph_execution"):
        result = await graph.ainvoke(state)

    if isinstance(result, dict):
        assistant_message = (
            result.get("final_response")
            or result.get("pending_question")
            or result.get("approval_message")
            or result.get("error")
            or "Unable to process request."
        )
    else:
        assistant_message = (
            result.final_response
            or result.pending_question
            or result.approval_message
            or result.error
            or "Unable to process request."
        )

    with record_stage("assistant_message_store"):
        await save_assistant_turn(
            user_id=user_id,
            conversation_id=conversation_id,
            content=assistant_message,
        )

    return ChatResponse(
        conversation_id=conversation_id,
        response=assistant_message,
    )
