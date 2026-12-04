from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import base64

from app.db.session import get_db
from app.core.security import get_current_user
from app.models import Connector, User

router = APIRouter()


class ConnectorCreate(BaseModel):

    name: str
    type: str

    # MYSQL
    host: str | None = None
    port: int | None = 3306
    database: str | None = None
    username: str | None = None
    password: str | None = None

    # GOOGLE DRIVE
    folder_url: str | None = None
    client_id: str | None = None
    client_secret: str | None = None
    refresh_token: str | None = None


def _encrypt(value: str) -> str:
    return base64.b64encode(value.encode()).decode()


def _decrypt(value: str) -> str:
    return base64.b64decode(value.encode()).decode()


@router.get("/")
async def list_connectors(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(Connector).order_by(Connector.created_at.desc()))
    connectors = result.scalars().all()
    return [
        {
            "id": c.id, "name": c.name, "type": c.type, "folder_url": c.folder_url,
            "status": c.status, "last_sync_at": c.last_sync_at,
            "error_message": c.error_message, "created_at": c.created_at,
        }
        for c in connectors
    ]


@router.post("/")
async def create_connector(
    data: ConnectorCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    connector = Connector(
        name=data.name,
        type="google_drive",
        folder_url=data.folder_url,
        client_id=data.client_id,
        client_secret_enc=_encrypt(data.client_secret),
        refresh_token_enc=_encrypt(data.refresh_token),
        status="connected",
        created_by=current_user.id,
    )
    db.add(connector)
    await db.commit()
    await db.refresh(connector)
    return {"id": connector.id, "name": connector.name, "status": connector.status}


@router.post("/{connector_id}/sync")
async def trigger_sync(
    connector_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Connector).where(Connector.id == connector_id))
    connector = result.scalar_one_or_none()
    if not connector:
        raise HTTPException(status_code=404, detail="Connector not found")
    
    connector.status = "running"
    await db.commit()
    
    # Trigger background sync
    import asyncio
    asyncio.create_task(_run_drive_sync(connector_id))
    
    return {"status": "sync_started"}


@router.delete("/{connector_id}")
async def delete_connector(
    connector_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Connector).where(Connector.id == connector_id))
    connector = result.scalar_one_or_none()
    if not connector:
        raise HTTPException(status_code=404, detail="Connector not found")
    connector.status = "disconnected"
    await db.commit()
    return {"success": True}


async def _run_drive_sync(connector_id: str):
    from app.workers.drive_sync import sync_google_drive_connector
    await sync_google_drive_connector(connector_id)
