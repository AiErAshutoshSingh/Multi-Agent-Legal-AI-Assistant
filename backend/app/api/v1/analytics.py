"""
LegalMind AI – Analytics API Routes
Dashboard data: usage stats, agent performance, model metrics.
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser
from app.core.database import get_db
from app.models.analytics import AnalyticsEvent
from app.models.chat import Chat, Message
from app.models.document import Document

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/dashboard", summary="Dashboard overview stats")
async def get_dashboard_stats(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Get all dashboard statistics for the current user."""
    user_id = current_user.id

    # Total chats
    chats_result = await db.execute(
        select(func.count(Chat.id)).where(Chat.user_id == user_id)
    )
    total_chats = chats_result.scalar() or 0

    # Total messages
    msgs_result = await db.execute(
        select(func.count(Message.id))
        .join(Chat, Message.chat_id == Chat.id)
        .where(Chat.user_id == user_id)
    )
    total_messages = msgs_result.scalar() or 0

    # Total documents
    docs_result = await db.execute(
        select(func.count(Document.id)).where(Document.user_id == user_id)
    )
    total_documents = docs_result.scalar() or 0

    # Average latency (last 7 days)
    seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
    latency_result = await db.execute(
        select(func.avg(AnalyticsEvent.latency_ms))
        .where(
            AnalyticsEvent.user_id == user_id,
            AnalyticsEvent.created_at >= seven_days_ago,
        )
    )
    avg_latency = round(latency_result.scalar() or 0, 1)

    # Daily message counts (last 7 days)
    daily_stats = []
    for i in range(6, -1, -1):
        day_start = datetime.now(timezone.utc) - timedelta(days=i)
        day_start = day_start.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)

        count_result = await db.execute(
            select(func.count(AnalyticsEvent.id)).where(
                AnalyticsEvent.user_id == user_id,
                AnalyticsEvent.created_at >= day_start,
                AnalyticsEvent.created_at < day_end,
            )
        )
        daily_stats.append({
            "date": day_start.strftime("%b %d"),
            "queries": count_result.scalar() or 0,
        })

    # Agent usage distribution
    agent_result = await db.execute(
        select(AnalyticsEvent.agent_type, func.count(AnalyticsEvent.id).label("count"))
        .where(AnalyticsEvent.user_id == user_id)
        .group_by(AnalyticsEvent.agent_type)
    )
    agent_usage = [
        {"agent": row.agent_type or "unknown", "count": row.count}
        for row in agent_result.all()
    ]

    # Success rate
    success_result = await db.execute(
        select(
            func.count(AnalyticsEvent.id).label("total"),
            func.sum(func.cast(AnalyticsEvent.success, Integer)).label("successful"),
        ).where(AnalyticsEvent.user_id == user_id)
    )
    from sqlalchemy import Integer
    success_row = success_result.first()
    total_events = success_row.total or 0
    successful_events = success_row.successful or 0
    success_rate = round(successful_events / total_events * 100, 1) if total_events > 0 else 100.0

    return {
        "success": True,
        "data": {
            "overview": {
                "total_chats": total_chats,
                "total_messages": total_messages,
                "total_documents": total_documents,
                "avg_latency_ms": avg_latency,
                "success_rate": success_rate,
            },
            "daily_usage": daily_stats,
            "agent_usage": agent_usage,
        },
    }
