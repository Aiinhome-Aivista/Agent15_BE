from fastapi import APIRouter, File, UploadFile, Depends, HTTPException, Response
from typing import List
import io
import pandas as pd
import pypdf
from sqlalchemy.orm import Session
from datetime import datetime

from app.core.database import get_db
from app.models import models
from app.services.vector_service import ingest_to_vector_db, delete_from_vector_db

router = APIRouter(
    prefix="/api/rulebook",
    tags=["rulebook"]
)

async def extract_text(file: UploadFile, content: bytes) -> str:
    filename = file.filename.lower()
    if filename.endswith(".pdf"):
        try:
            reader = pypdf.PdfReader(io.BytesIO(content))
            text = ""
            for page in reader.pages:
                text += page.extract_text() or ""
            return text
        except Exception as e:
            raise ValueError(f"Failed to parse PDF: {str(e)}")
    elif filename.endswith(".csv"):
        try:
            df = pd.read_csv(io.BytesIO(content), encoding="latin1")
            return df.to_csv(index=False)
        except Exception as e:
            raise ValueError(f"Failed to parse CSV: {str(e)}")
    else:
        raise ValueError("Unsupported file type. Only PDF and CSV are allowed.")

def chunk_text(text: str, chunk_size: int = 1500, chunk_overlap: int = 200) -> List[str]:
    chunks = []
    if not text:
        return chunks
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start += chunk_size - chunk_overlap
    return chunks

@router.post("/upload")
async def upload_rulebooks(
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db)
):
    max_size = 20 * 1024 * 1024  # 20MB
    results = []
    
    for file in files:
        filename = file.filename
        ext = filename.split('.')[-1].lower() if '.' in filename else ''
        if ext not in ['pdf', 'csv']:
            results.append({
                "filename": filename,
                "status": "error",
                "message": "Only PDF and CSV file formats are allowed."
            })
            continue
            
        try:
            file_bytes = await file.read()
            file_size = len(file_bytes)
            
            if file_size > max_size:
                results.append({
                    "filename": filename,
                    "status": "error",
                    "message": f"File exceeds the 20MB limit (size: {file_size / (1024*1024):.2f}MB)."
                })
                continue
                
            try:
                extracted_text = await extract_text(file, file_bytes)
            except Exception as ex:
                results.append({
                    "filename": filename,
                    "status": "error",
                    "message": f"Text extraction failed: {str(ex)}"
                })
                continue
                
            vector_ids = []
            if extracted_text.strip():
                chunks = chunk_text(extracted_text)
                for idx, chunk in enumerate(chunks):
                    meta = {
                        "source": "rulebook",
                        "filename": filename,
                        "chunk_index": idx,
                        "total_chunks": len(chunks),
                        "uploaded_at": datetime.now().isoformat()
                    }
                    doc_id = ingest_to_vector_db(chunk, metadata=meta)
                    if doc_id:
                        vector_ids.append(doc_id)
            
            vector_ids_str = ",".join(vector_ids) if vector_ids else None
            mime_type = file.content_type or f"application/{ext}"
            
            db_file = models.RulebookFile(
                filename=filename,
                file_type=mime_type,
                file_size=file_size,
                file_content=file_bytes,
                vector_ids=vector_ids_str
            )
            db.add(db_file)
            db.commit()
            
            results.append({
                "filename": filename,
                "status": "success",
                "message": f"Successfully uploaded and indexed {len(vector_ids)} chunks in RAG Vector DB.",
                "size_mb": f"{file_size / (1024*1024):.2f}MB"
            })
        except Exception as e:
            db.rollback()
            results.append({
                "filename": filename,
                "status": "error",
                "message": f"Upload failed: {str(e)}"
            })
            
    return {"status": "completed", "files": results}

@router.get("/files")
def get_rulebook_files(db: Session = Depends(get_db)):
    files = db.query(models.RulebookFile).order_by(models.RulebookFile.id.desc()).all()
    result = []
    for f in files:
        result.append({
            "id": f.id,
            "filename": f.filename,
            "file_type": f.file_type,
            "file_size": f.file_size,
            "upload_date": f.upload_date.strftime("%Y-%m-%d %H:%M:%S") if f.upload_date else "Unknown"
        })
    return result

@router.get("/files/{file_id}/download")
def download_rulebook_file(file_id: int, db: Session = Depends(get_db)):
    db_file = db.query(models.RulebookFile).filter(models.RulebookFile.id == file_id).first()
    if not db_file:
        raise HTTPException(status_code=404, detail="File not found")
        
    return Response(
        content=db_file.file_content,
        media_type=db_file.file_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{db_file.filename}\""
        }
    )

@router.delete("/files/{file_id}")
def delete_rulebook_file(file_id: int, db: Session = Depends(get_db)):
    db_file = db.query(models.RulebookFile).filter(models.RulebookFile.id == file_id).first()
    if not db_file:
        raise HTTPException(status_code=404, detail="File not found")
        
    try:
        if db_file.vector_ids:
            doc_ids = db_file.vector_ids.split(",")
            delete_from_vector_db(doc_ids)
            
        db.delete(db_file)
        db.commit()
        return {"status": "success", "message": f"File '{db_file.filename}' deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete file: {str(e)}")
