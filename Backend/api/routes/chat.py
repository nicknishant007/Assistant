from fastapi import APIRouter, Depends
from schemas.chat import (ChatRequest,ChatResponse)
from services.chat_service import chat_service
from dependencies.auth import UserIdentity, get_async_current_user

router = APIRouter(
    prefix="/chat",
    tags=["Chat"]
)


@router.post(
    "",
    response_model=ChatResponse
)
async def chat(
    data: ChatRequest,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    return await chat_service(
        user_id=current_user.id,
        conversation_id=data.conversation_id,
        message=data.message
    )
