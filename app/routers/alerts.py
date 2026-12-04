from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.core.database import get_db
from app.models import models

router = APIRouter(
    prefix="/api/alerts",
    tags=["alerts"]
)

@router.get("/")
def get_alerts(db: Session = Depends(get_db)):
    alerts = db.query(models.Alert).order_by(desc(models.Alert.created_at)).limit(50).all()
    
    # Format for UI
    result = []
    for a in alerts:
        result.append({
            "id": a.id,
            "title": a.type,
            "description": a.description,
            "severity": a.severity,
            "time": a.created_at.strftime("%b %d, %H:%M") if a.created_at else "Just now"
        })
    return result
