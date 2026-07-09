"""
LegalMind AI – Chat API Routes
Handles chat sessions, message sending, streaming, and history.
"""

import json
import time
import uuid
from typing import Annotated, AsyncGenerator, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import run_legal_agents, stream_legal_response
from app.auth.dependencies import CurrentUser
from app.core.database import get_db
from app.core.logging import get_logger
from app.models.chat import Chat, ChatStatus, Message, MessageRole
from app.models.analytics import AnalyticsEvent
from app.schemas.schemas import (
    ChatCreateRequest,
    ChatResponse,
    MessageRequest,
    MessageResponse,
    PaginationParams,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("/", response_model=ChatResponse, status_code=201, summary="Create chat session")
async def create_chat(
    payload: ChatCreateRequest,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ChatResponse:
    """Create a new chat session."""
    chat = Chat(
        user_id=current_user.id,
        title=payload.title or "New Legal Consultation",
        agent_type=payload.agent_type,
        status=ChatStatus.ACTIVE,
    )
    db.add(chat)
    await db.flush()
    await db.refresh(chat)

    logger.info("Chat created", chat_id=str(chat.id), user_id=str(current_user.id))

    return ChatResponse(
        id=chat.id,
        title=chat.title,
        status=chat.status.value,
        is_bookmarked=chat.is_bookmarked,
        agent_type=chat.agent_type,
        message_count=0,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
    )


@router.get("/", summary="List all chats")
async def list_chats(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = 1,
    per_page: int = 20,
) -> dict:
    """List all chat sessions for the current user."""
    offset = (page - 1) * per_page
    result = await db.execute(
        select(Chat)
        .where(Chat.user_id == current_user.id)
        .order_by(desc(Chat.updated_at))
        .offset(offset)
        .limit(per_page)
    )
    chats = result.scalars().all()

    return {
        "success": True,
        "data": [
            {
                "id": str(c.id),
                "title": c.title,
                "status": c.status.value,
                "is_bookmarked": c.is_bookmarked,
                "agent_type": c.agent_type,
                "created_at": c.created_at.isoformat(),
                "updated_at": c.updated_at.isoformat(),
            }
            for c in chats
        ],
        "page": page,
        "per_page": per_page,
    }


@router.get("/{chat_id}/messages", summary="Get chat messages")
async def get_messages(
    chat_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = 1,
    per_page: int = 50,
) -> dict:
    """Get paginated messages for a chat session."""
    # Verify ownership
    chat_result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == current_user.id)
    )
    chat = chat_result.scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    offset = (page - 1) * per_page
    msg_result = await db.execute(
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(Message.created_at)
        .offset(offset)
        .limit(per_page)
    )
    messages = msg_result.scalars().all()

    return {
        "success": True,
        "chat_id": str(chat_id),
        "data": [
            {
                "id": str(m.id),
                "role": m.role.value,
                "content": m.content,
                "agent_used": m.agent_used,
                "model_used": m.model_used,
                "citations": m.citations,
                "sources": m.sources,
                "tokens_used": m.tokens_used,
                "latency_ms": m.latency_ms,
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
    }


@router.post("/send", summary="Send a message (non-streaming)")
async def send_message(
    payload: MessageRequest,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> dict:
    """
    Send a message and get a complete response (non-streaming).
    Creates a new chat if chat_id is not provided.
    """
    # Get or create chat
    if payload.chat_id:
        chat_result = await db.execute(
            select(Chat).where(Chat.id == payload.chat_id, Chat.user_id == current_user.id)
        )
        chat = chat_result.scalar_one_or_none()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")
    else:
        chat = Chat(
            user_id=current_user.id,
            title=payload.content[:60] + "..." if len(payload.content) > 60 else payload.content,
            status=ChatStatus.ACTIVE,
        )
        db.add(chat)
        await db.flush()

    # Save user message
    user_msg = Message(
        chat_id=chat.id,
        role=MessageRole.USER,
        content=payload.content,
    )
    db.add(user_msg)
    await db.flush()

    # Fetch conversation history
    history_result = await db.execute(
        select(Message)
        .where(Message.chat_id == chat.id)
        .order_by(Message.created_at)
        .limit(20)
    )
    history_messages = history_result.scalars().all()
    chat_history = [
        {"role": m.role.value, "content": m.content}
        for m in history_messages[:-1]  # Exclude the message we just added
    ]

    # Run agents
    start_time = time.perf_counter()
    result = await run_legal_agents(
        user_query=payload.content,
        user_id=str(current_user.id),
        session_id=str(chat.id),
        chat_history=chat_history,
    )
    latency_ms = int((time.perf_counter() - start_time) * 1000)

    # Save assistant response
    assistant_msg = Message(
        chat_id=chat.id,
        role=MessageRole.ASSISTANT,
        content=result["response"],
        agent_used=",".join(result.get("agents_used", [])),
        model_used=result.get("model_used", ""),
        latency_ms=latency_ms,
        citations=result.get("citations", []),
        sources=result.get("sources", []),
    )
    db.add(assistant_msg)

    # Update chat title if first message
    if chat.title in ("New Legal Consultation", "New Chat"):
        chat.title = payload.content[:80]

    await db.flush()
    await db.refresh(assistant_msg)

    # Log analytics in background
    background_tasks.add_task(
        _log_analytics,
        user_id=str(current_user.id),
        event_type="chat_message",
        result=result,
        latency_ms=latency_ms,
    )

    return {
        "success": True,
        "chat_id": str(chat.id),
        "message": {
            "id": str(assistant_msg.id),
            "role": "assistant",
            "content": result["response"],
            "agent_used": assistant_msg.agent_used,
            "model_used": assistant_msg.model_used,
            "citations": result.get("citations", []),
            "latency_ms": latency_ms,
            "created_at": assistant_msg.created_at.isoformat(),
        },
    }


@router.post("/stream", summary="Send a message (streaming SSE)")
async def stream_message(
    payload: MessageRequest,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StreamingResponse:
    """
    Stream a legal assistant response using Server-Sent Events (SSE).
    Returns chunks as they are generated by Groq.
    """
    # Get or create chat
    if payload.chat_id:
        chat_result = await db.execute(
            select(Chat).where(Chat.id == payload.chat_id, Chat.user_id == current_user.id)
        )
        chat = chat_result.scalar_one_or_none()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")
    else:
        chat = Chat(
            user_id=current_user.id,
            title=payload.content[:60] + "..." if len(payload.content) > 60 else payload.content,
            status=ChatStatus.ACTIVE,
        )
        db.add(chat)
        await db.flush()

    chat_id = chat.id

    # Save user message
    user_msg = Message(
        chat_id=chat_id,
        role=MessageRole.USER,
        content=payload.content,
    )
    db.add(user_msg)
    await db.flush()

    # Fetch history
    history_result = await db.execute(
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(Message.created_at)
        .limit(20)
    )
    chat_history = [
        {"role": m.role.value, "content": m.content}
        for m in history_result.scalars().all()[:-1]
    ]

    await db.commit()  # Commit before streaming (session lifecycle)

    async def event_generator() -> AsyncGenerator[str, None]:
        """Generate SSE-formatted chunks."""
        full_response = []

        # Send chat_id first
        yield f"data: {json.dumps({'type': 'init', 'chat_id': str(chat_id)})}\n\n"

        try:
            async for chunk in stream_legal_response(
                user_query=payload.content,
                user_id=str(current_user.id),
                session_id=str(chat_id),
                chat_history=chat_history,
            ):
                full_response.append(chunk)
                yield f"data: {json.dumps({'type': 'chunk', 'content': chunk})}\n\n"

        except Exception as exc:
            logger.error("Streaming error", error=str(exc))
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

        finally:
            # Save complete response to DB
            complete_response = "".join(full_response)
            async with db as session:
                try:
                    new_chat = await session.get(Chat, chat_id)
                    assistant_msg = Message(
                        chat_id=chat_id,
                        role=MessageRole.ASSISTANT,
                        content=complete_response,
                        model_used="llama-3.3-70b-versatile",
                    )
                    session.add(assistant_msg)
                    await session.commit()
                except Exception as save_exc:
                    logger.error("Failed to save streamed response", error=str(save_exc))

            yield f"data: {json.dumps({'type': 'done', 'chat_id': str(chat_id)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.delete("/{chat_id}", summary="Delete a chat")
async def delete_chat(
    chat_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Delete a chat session and all its messages."""
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == current_user.id)
    )
    chat = result.scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    await db.delete(chat)
    return {"success": True, "message": "Chat deleted successfully"}


@router.patch("/{chat_id}/bookmark", summary="Toggle bookmark")
async def toggle_bookmark(
    chat_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Toggle bookmark status for a chat."""
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == current_user.id)
    )
    chat = result.scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    chat.is_bookmarked = not chat.is_bookmarked
    await db.flush()
    return {"success": True, "is_bookmarked": chat.is_bookmarked}


async def _log_analytics(user_id: str, event_type: str, result: dict, latency_ms: int) -> None:
    """Background task: log analytics event."""
    from app.core.database import get_db_context

    async with get_db_context() as db:
        try:
            event = AnalyticsEvent(
                user_id=uuid.UUID(user_id),
                event_type=event_type,
                agent_type=",".join(result.get("agents_used", [])),
                model_used=result.get("model_used", ""),
                latency_ms=latency_ms,
                success=result.get("error") is None,
                error_type=result.get("error"),
            )
            db.add(event)
        except Exception as exc:
            logger.error("Analytics log failed", error=str(exc))
