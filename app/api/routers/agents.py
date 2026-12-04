from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.session import get_db
from app.core.security import get_current_user
from app.models import User, AgentExecutionLog

router = APIRouter()

@router.get("/logs")
async def get_agent_logs(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(AgentExecutionLog).order_by(desc(AgentExecutionLog.started_at)).limit(100))
    logs = result.scalars().all()
    return [
        {"id": l.id, "run_id": l.run_id, "agent_name": l.agent_name, "status": l.status,
         "duration_ms": l.duration_ms, "input_tokens": l.input_tokens, "output_tokens": l.output_tokens,
         "error": l.error, "started_at": l.started_at}
        for l in logs
    ]

@router.get("/status")
async def agent_status(current_user: User = Depends(get_current_user)):
    return {
        "agents": [
            {"name": "orchestrator", "status": "running"},
            {"name": "anomaly_detection", "status": "idle"},
            {"name": "triage", "status": "idle"},
            {"name": "communication", "status": "idle"},
            {"name": "closure_escalation", "status": "idle"},
        ]
    }
