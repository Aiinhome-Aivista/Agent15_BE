import asyncio
from app.core.database import SessionLocal
from app.services.insights_service import update_all_vendor_analytics

async def run():
    db = SessionLocal()
    try:
        await update_all_vendor_analytics(db)
    finally:
        db.close()

if __name__ == "__main__":
    asyncio.run(run())
