from fastapi import APIRouter, Depends, HTTPException

from dependencies.auth import UserIdentity, get_async_current_user
from services.conversation_service import (
    delete_user_conversation,
    get_user_conversation_detail,
    list_user_conversations,
)


router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("")
async def list_conversations(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    return await list_user_conversations(current_user.id)


@router.get("/{conversation_id}")
async def get_conversation_detail(
    conversation_id: str,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    result = await get_user_conversation_detail(
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    if result is None:
        raise HTTPException(404, "Conversation not found")
    return result


@router.delete("/{conversation_id}")
async def remove_conversation(
    conversation_id: str,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    deleted = await delete_user_conversation(
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    if not deleted:
        raise HTTPException(404, "Conversation not found")
    return {"success": True}
