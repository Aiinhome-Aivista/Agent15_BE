from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.session import get_db
from app.core.security import get_current_user
from app.models import User, Notification

router = APIRouter()

@router.get("/")
async def list_notifications(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Notification).order_by(desc(Notification.sent_at)).limit(50))
    notifs = result.scalars().all()
    return [
        {"id": n.id, "case_id": n.case_id, "channel": n.channel,
         "subject": n.subject, "status": n.status, "sent_at": n.sent_at}
        for n in notifs
    ]
