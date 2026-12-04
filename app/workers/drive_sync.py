"""
Google Drive Ingestion Agent
Authenticates with Google Drive OAuth2 and scans for new CSV/XLSX files.
"""
import os
import io
import base64
from datetime import datetime
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models import Connector, UploadedFile


async def sync_google_drive_connector(connector_id: str):
    """Scan a Google Drive folder for new files and ingest them."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Connector).where(Connector.id == connector_id))
        connector = result.scalar_one_or_none()
        if not connector:
            return
        
        try:
            connector.status = "running"
            await db.commit()

            # Decrypt credentials
            client_secret = base64.b64decode(connector.client_secret_enc.encode()).decode()
            refresh_token = base64.b64decode(connector.refresh_token_enc.encode()).decode()
            
            # Get access token
            import httpx
            token_response = await _get_access_token(connector.client_id, client_secret, refresh_token)
            if not token_response:
                connector.status = "error"
                connector.error_message = "Failed to refresh OAuth token"
                await db.commit()
                return

            access_token = token_response.get("access_token")
            
            # Extract folder ID from URL
            folder_id = _extract_folder_id(connector.folder_url)
            if not folder_id:
                connector.status = "error"
                connector.error_message = "Invalid Google Drive folder URL"
                await db.commit()
                return

            # List files in folder
            files = await _list_drive_files(access_token, folder_id)
            
            processed = 0
            for file_meta in files:
                if not file_meta["name"].endswith((".csv", ".xlsx")):
                    continue
                
                # Check if already processed
                existing = await db.execute(
                    select(UploadedFile).where(UploadedFile.filename == f"gdrive_{file_meta['id']}_{file_meta['name']}")
                )
                if existing.scalar_one_or_none():
                    continue
                
                # Download file
                content = await _download_file(access_token, file_meta["id"])
                if not content:
                    continue
                
                # Save locally
                import uuid as uuid_module
                file_id = str(uuid_module.uuid4())
                ext = file_meta["name"].rsplit(".", 1)[-1]
                save_path = f"/app/uploads/{file_id}.{ext}"
                
                os.makedirs("/app/uploads", exist_ok=True)
                with open(save_path, "wb") as f:
                    f.write(content)
                
                uploaded = UploadedFile(
                    id=file_id,
                    filename=f"gdrive_{file_meta['id']}_{file_meta['name']}",
                    file_type=ext,
                    file_path=save_path,
                    connector_id=connector_id,
                    processed=False,
                )
                db.add(uploaded)
                await db.flush()
                
                # Ingest + detect
                from app.services.ingestion import ingest_file
                from app.agents.orchestrator import process_uploaded_file
                await ingest_file(db, save_path, file_id)
                await process_uploaded_file(file_id)
                
                processed += 1

            connector.status = "connected"
            connector.last_sync_at = datetime.utcnow()
            connector.error_message = None
            await db.commit()

        except Exception as e:
            connector.status = "error"
            connector.error_message = str(e)[:500]
            await db.commit()


async def _get_access_token(client_id: str, client_secret: str, refresh_token: str) -> dict:
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                }
            )
            response.raise_for_status()
            return response.json()
    except Exception as e:
        print(f"OAuth error: {e}")
        return None


async def _list_drive_files(access_token: str, folder_id: str) -> list:
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                "https://www.googleapis.com/drive/v3/files",
                params={
                    "q": f"'{folder_id}' in parents and (mimeType='text/csv' or name contains '.xlsx')",
                    "fields": "files(id, name, modifiedTime)",
                },
                headers={"Authorization": f"Bearer {access_token}"}
            )
            response.raise_for_status()
            return response.json().get("files", [])
    except Exception as e:
        print(f"Drive list error: {e}")
        return []


async def _download_file(access_token: str, file_id: str) -> bytes:
    import httpx
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.get(
                f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media",
                headers={"Authorization": f"Bearer {access_token}"}
            )
            response.raise_for_status()
            return response.content
    except Exception as e:
        print(f"Drive download error: {e}")
        return None


def _extract_folder_id(url: str) -> str:
    """Extract folder ID from Google Drive URL."""
    if not url:
        return None
    if "/folders/" in url:
        return url.split("/folders/")[1].split("?")[0].split("/")[0]
    if "id=" in url:
        return url.split("id=")[1].split("&")[0]
    return url.strip()
