# rag.py
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
import aiofiles, os, uuid

from app.db.session import get_db
from app.core.security import get_current_user
from app.models import User

router = APIRouter()


@router.post("/upload")
async def upload_policy(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.agents.rag_agent import ingest_policy_document
    
    if not file.filename.endswith((".pdf", ".docx", ".txt")):
        raise HTTPException(status_code=400, detail="Only PDF, DOCX, TXT files supported")
    
    content = await file.read()
    text = content.decode("utf-8", errors="ignore")
    
    result = await ingest_policy_document(text, file.filename)
    return {"filename": file.filename, "chunks_indexed": result.get("chunks", 0)}


@router.get("/status")
async def rag_status(current_user: User = Depends(get_current_user)):
    from app.agents.rag_agent import ensure_collection
    collection = await ensure_collection()
    return {"status": "ready" if collection else "unavailable"}
