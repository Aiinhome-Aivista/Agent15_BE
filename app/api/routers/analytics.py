from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from datetime import datetime, timedelta

from app.db.session import get_db
from app.core.security import get_current_user
from app.models import ExceptionCase, Vendor, PurchaseOrder, AgentExecutionLog, User

router = APIRouter()


@router.get("/summary")
async def get_summary(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    total_cases = await db.execute(select(func.count(ExceptionCase.id)))
    critical_cases = await db.execute(select(func.count(ExceptionCase.id)).where(ExceptionCase.severity == "critical", ExceptionCase.status != "closed"))
    open_cases = await db.execute(select(func.count(ExceptionCase.id)).where(ExceptionCase.status.in_(["open", "notified", "under_review"])))
    total_vendors = await db.execute(select(func.count(Vendor.id)))
    
    # SLA breached
    now = datetime.utcnow()
    sla_breached = await db.execute(
        select(func.count(ExceptionCase.id)).where(
            ExceptionCase.sla_deadline < now,
            ExceptionCase.status.not_in(["closed"])
        )
    )
    
    return {
        "total_cases": total_cases.scalar(),
        "critical_cases": critical_cases.scalar(),
        "open_cases": open_cases.scalar(),
        "total_vendors": total_vendors.scalar(),
        "sla_breached": sla_breached.scalar(),
    }


@router.get("/cases-by-severity")
async def cases_by_severity(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(
        select(ExceptionCase.severity, func.count(ExceptionCase.id).label("count"))
        .group_by(ExceptionCase.severity)
    )
    rows = result.all()
    return [{"severity": r.severity, "count": r.count} for r in rows]


@router.get("/cases-by-type")
async def cases_by_type(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(
        select(ExceptionCase.anomaly_type, func.count(ExceptionCase.id).label("count"))
        .group_by(ExceptionCase.anomaly_type)
    )
    rows = result.all()
    return [{"type": r.anomaly_type, "count": r.count} for r in rows]


@router.get("/cases-trend")
async def cases_trend(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Cases per day for the last 30 days."""
    since = datetime.utcnow() - timedelta(days=30)
    result = await db.execute(
        select(
            func.date(ExceptionCase.created_at).label("date"),
            func.count(ExceptionCase.id).label("count")
        )
        .where(ExceptionCase.created_at >= since)
        .group_by(func.date(ExceptionCase.created_at))
        .order_by(func.date(ExceptionCase.created_at))
    )
    rows = result.all()
    return [{"date": str(r.date), "count": r.count} for r in rows]


@router.get("/vendor-risk")
async def vendor_risk(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Top 10 vendors by risk score."""
    result = await db.execute(
        select(Vendor).order_by(desc(Vendor.risk_score)).limit(10)
    )
    vendors = result.scalars().all()
    return [
        {
            "id": v.id, "name": v.name, "category": v.category,
            "risk_score": v.risk_score, "total_spend": float(v.total_spend or 0),
            "flagged_count": v.flagged_count,
        }
        for v in vendors
    ]


@router.get("/spend-by-category")
async def spend_by_category(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(
        select(Vendor.category, func.sum(PurchaseOrder.amount).label("total"))
        .join(PurchaseOrder, PurchaseOrder.vendor_id == Vendor.id)
        .group_by(Vendor.category)
        .order_by(desc("total"))
        .limit(10)
    )
    rows = result.all()
    return [{"category": r.category or "General", "total": float(r.total or 0)} for r in rows]


@router.get("/agent-stats")
async def agent_stats(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(
        select(
            AgentExecutionLog.agent_name,
            func.count(AgentExecutionLog.id).label("runs"),
            func.avg(AgentExecutionLog.duration_ms).label("avg_duration"),
            func.sum(AgentExecutionLog.input_tokens + AgentExecutionLog.output_tokens).label("total_tokens"),
        ).group_by(AgentExecutionLog.agent_name)
    )
    rows = result.all()
    return [
        {
            "agent": r.agent_name,
            "runs": r.runs,
            "avg_duration_ms": round(float(r.avg_duration or 0), 0),
            "total_tokens": int(r.total_tokens or 0),
        }
        for r in rows
    ]
