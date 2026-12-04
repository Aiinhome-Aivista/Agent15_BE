from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.session import get_db
from app.core.security import get_current_user
from app.models import User, Vendor

router = APIRouter()

@router.get("/")
async def list_vendors(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Vendor).order_by(desc(Vendor.risk_score)).limit(100))
    vendors = result.scalars().all()
    return [
        {"id": v.id, "name": v.name, "category": v.category, "risk_score": v.risk_score,
         "total_spend": float(v.total_spend or 0), "flagged_count": v.flagged_count,
         "last_flagged_at": v.last_flagged_at, "created_at": v.created_at}
        for v in vendors
    ]
