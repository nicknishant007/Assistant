from datetime import datetime

from sqlalchemy import delete, select

from database.models.agent_conversation import AgentConversation
from database.models.conversation_message import ConversationMessage


def create_conversation(
    db,
    user_id: str,
    title: str = "New Conversation"
):

    conversation = AgentConversation(
        user_id=user_id,
        conversation_title=title
    )

    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    return conversation


def get_conversation(
    db,
    conversation_id: str,
    user_id:str
):

    return (
        db.query(AgentConversation)
        .filter(
            AgentConversation.id == conversation_id,
            AgentConversation.user_id==user_id
        )
        .first()
    )


def add_message(
    db,
    conversation_id: str,
    role: str,
    content: str
):

    message = ConversationMessage(
        conversation_id=conversation_id,
        role=role,
        content=content
    )

    db.add(message)
    db.commit()

    return message


def get_recent_messages(
    db,
    conversation_id: str,
    limit: int = 55
):

    messages=(
        db.query(ConversationMessage)
        .filter(ConversationMessage.conversation_id== conversation_id)
        .order_by(ConversationMessage.created_at.desc())
        .limit(limit)
        .all()
    )

    messages.reverse()
    return messages

def get_messages(
        db,
        conversation_id: str
):
    messages=(db.query(ConversationMessage)
              .filter(ConversationMessage.conversation_id==conversation_id)
              .order_by(ConversationMessage.created_at.asc()).all())
    return messages


def get_user_conversations(db, user_id: str):
    return (
        db.query(AgentConversation)
        .filter(AgentConversation.user_id == user_id)
        .order_by(AgentConversation.updated_at.desc())
        .all()
    )

def delete_conversation(db, conversation_id: str, user_id: str) -> bool:
    conversation = get_conversation(
        db=db,
        conversation_id=conversation_id,
        user_id=user_id,
    )
    if not conversation:
        return False

    db.query(ConversationMessage).filter(
        ConversationMessage.conversation_id == conversation.id
    ).delete()

    deleted_rows = (
        db.query(AgentConversation)
        .filter(
            AgentConversation.id == conversation_id,
            AgentConversation.user_id == user_id,
        )
        .delete(synchronize_session=False)
    )
    if not deleted_rows:
        db.rollback()
        return False

    db.commit()
    return True


async def prepare_chat_turn(
    user_id: str,
    message: str,
    conversation_id: str | None = None,
    history_limit: int = 50,
) -> tuple[str, list[dict[str, str]]]:
    """Resolve ownership, read recent history, and persist the user turn."""
    from database.session import async_session_scope

    async with async_session_scope() as db:
        conversation = None
        if conversation_id:
            conversation = await db.scalar(
                select(AgentConversation).where(
                    AgentConversation.id == conversation_id,
                    AgentConversation.user_id == user_id,
                )
            )

        # Preserve the existing behavior: a missing or unowned ID starts a
        # fresh conversation owned by the authenticated user.
        if conversation is None:
            conversation = AgentConversation(
                user_id=user_id,
                conversation_title=message[:50],
            )
            db.add(conversation)
            await db.flush()

        rows = (
            await db.scalars(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conversation.id)
                .order_by(
                    ConversationMessage.created_at.desc(),
                    ConversationMessage.id.desc(),
                )
                .limit(history_limit)
            )
        ).all()
        history = [
            {"role": row.role, "content": row.content}
            for row in reversed(rows)
        ]

        db.add(
            ConversationMessage(
                conversation_id=conversation.id,
                role="user",
                content=message,
            )
        )
        conversation.updated_at = datetime.utcnow()
        await db.commit()
        return conversation.id, history


async def save_assistant_turn(
    user_id: str,
    conversation_id: str,
    content: str,
) -> bool:
    """Save an assistant turn only while the user still owns the conversation."""
    from database.session import async_session_scope

    async with async_session_scope() as db:
        conversation = await db.scalar(
            select(AgentConversation).where(
                AgentConversation.id == conversation_id,
                AgentConversation.user_id == user_id,
            )
        )
        if conversation is None:
            return False

        conversation.updated_at = datetime.utcnow()
        db.add(
            ConversationMessage(
                conversation_id=conversation_id,
                role="assistant",
                content=content,
            )
        )
        await db.commit()
        return True


async def list_user_conversations(user_id: str) -> list[dict]:
    from database.session import async_session_scope

    async with async_session_scope() as db:
        rows = (
            await db.scalars(
                select(AgentConversation)
                .where(AgentConversation.user_id == user_id)
                .order_by(
                    AgentConversation.updated_at.desc(),
                    AgentConversation.id.desc(),
                )
            )
        ).all()
        return [
            {
                "id": row.id,
                "title": row.conversation_title or "New Conversation",
                "updatedAt": row.updated_at.isoformat(),
            }
            for row in rows
        ]


async def get_user_conversation_detail(
    user_id: str,
    conversation_id: str,
) -> dict | None:
    from database.session import async_session_scope

    async with async_session_scope() as db:
        conversation = await db.scalar(
            select(AgentConversation).where(
                AgentConversation.id == conversation_id,
                AgentConversation.user_id == user_id,
            )
        )
        if conversation is None:
            return None

        rows = (
            await db.scalars(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conversation_id)
                .order_by(
                    ConversationMessage.created_at.asc(),
                    ConversationMessage.id.asc(),
                )
            )
        ).all()
        return {
            "conversation": {
                "id": conversation.id,
                "title": conversation.conversation_title or "New Conversation",
                "updatedAt": conversation.updated_at.isoformat(),
            },
            "messages": [
                {
                    "id": row.id,
                    "conversationId": row.conversation_id,
                    "role": row.role,
                    "content": row.content,
                    "createdAt": row.created_at.isoformat(),
                }
                for row in rows
            ],
        }


async def delete_user_conversation(user_id: str, conversation_id: str) -> bool:
    from database.session import async_session_scope

    async with async_session_scope() as db:
        conversation = await db.scalar(
            select(AgentConversation.id).where(
                AgentConversation.id == conversation_id,
                AgentConversation.user_id == user_id,
            )
        )
        if conversation is None:
            return False

        await db.execute(
            delete(ConversationMessage).where(
                ConversationMessage.conversation_id == conversation_id
            )
        )
        await db.execute(
            delete(AgentConversation).where(
                AgentConversation.id == conversation_id,
                AgentConversation.user_id == user_id,
            )
        )
        await db.commit()
        return True
