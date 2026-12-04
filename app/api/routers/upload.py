# upload.py
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
import aiofiles
import os
import uuid

from app.db.session import get_db
from app.core.security import get_current_user
from app.models import UploadedFile, User

router = APIRouter()


@router.post("/")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not file.filename.endswith((".csv", ".xlsx")):
        raise HTTPException(status_code=400, detail="Only CSV and XLSX files are supported")

    file_id = str(uuid.uuid4())
    ext = file.filename.rsplit(".", 1)[-1]
    save_path = f"./uploads/{file_id}.{ext}"

    os.makedirs("./uploads", exist_ok=True)
    async with aiofiles.open(save_path, "wb") as f:
        content = await file.read()
        await f.write(content)

    uploaded = UploadedFile(
        id=file_id,
        filename=file.filename,
        file_type=ext,
        file_path=save_path,
        uploader_id=current_user.id,
        processed=False,
    )
    db.add(uploaded)
    await db.commit()

    # Background: ingest + detect
    background_tasks.add_task(_process_file, file_id, save_path, db.__class__)

    return {"file_id": file_id, "filename": file.filename, "status": "processing"}


@router.get("/")
async def list_uploads(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    from sqlalchemy import select, desc
    result = await db.execute(select(UploadedFile).order_by(desc(UploadedFile.created_at)).limit(50))
    files = result.scalars().all()
    return [
        {"id": f.id, "filename": f.filename, "file_type": f.file_type, "processed": f.processed, "row_count": f.row_count, "created_at": f.created_at}
        for f in files
    ]


async def _process_file(file_id: str, file_path: str, session_class):
    from app.db.session import AsyncSessionLocal
    from app.services.ingestion import ingest_file
    from app.agents.orchestrator import process_uploaded_file
    import traceback

    print("========== BACKGROUND TASK START ==========")
    print("FILE ID:", file_id)
    print("FILE PATH:", file_path)

    async with AsyncSessionLocal() as db:
        try:
            print("========== INGEST START ==========")

            await ingest_file(db, file_path, file_id)

            print("========== INGEST SUCCESS ==========")

            print("========== ORCHESTRATOR START ==========")

            await process_uploaded_file(file_id)

            print("========== ORCHESTRATOR SUCCESS ==========")

        except Exception as e:
            print("========== FILE PROCESSING ERROR ==========")
            print(str(e))

            traceback.print_exc()