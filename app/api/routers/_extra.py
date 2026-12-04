from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.session import get_db
from app.core.security import get_current_user
from app.models import User

agents_router = APIRouter()
vendors_router = APIRouter()
notifications_router = APIRouter()
chat_router = APIRouter()


@agents_router.get("/logs")
async def get_agent_logs(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.models import AgentExecutionLog
    result = await db.execute(select(AgentExecutionLog).order_by(desc(AgentExecutionLog.started_at)).limit(100))
    logs = result.scalars().all()
    return [
        {
            "id": l.id, "run_id": l.run_id, "agent_name": l.agent_name,
            "status": l.status, "duration_ms": l.duration_ms,
            "input_tokens": l.input_tokens, "output_tokens": l.output_tokens,
            "error": l.error, "started_at": l.started_at,
        }
        for l in logs
    ]


@vendors_router.get("/")
async def list_vendors(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.models import Vendor
    from sqlalchemy import desc
    result = await db.execute(select(Vendor).order_by(desc(Vendor.risk_score)).limit(100))
    vendors = result.scalars().all()
    return [
        {
            "id": v.id, "name": v.name, "category": v.category,
            "risk_score": v.risk_score, "total_spend": float(v.total_spend or 0),
            "flagged_count": v.flagged_count, "last_flagged_at": v.last_flagged_at,
        }
        for v in vendors
    ]


@notifications_router.get("/")
async def list_notifications(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.models import Notification
    result = await db.execute(select(Notification).order_by(desc(Notification.sent_at)).limit(50))
    notifs = result.scalars().all()
    return [
        {
            "id": n.id, "case_id": n.case_id, "channel": n.channel,
            "subject": n.subject, "status": n.status, "sent_at": n.sent_at,
        }
        for n in notifs
    ]


@chat_router.post("/message")
async def chat_message(body: dict, current_user: User = Depends(get_current_user)):
    from app.agents.rag_agent import chat_with_rag
    question = body.get("message", "")
    history = body.get("history", [])
    answer = await chat_with_rag(question, history)
    return {"response": answer, "sources": []}
