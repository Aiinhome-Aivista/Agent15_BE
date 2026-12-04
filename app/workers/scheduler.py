"""
Background scheduler - runs every 2 minutes for Google Drive sync
and SLA tracking.
"""
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
import asyncio
import logging

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()


def start_scheduler():
    scheduler.add_job(
        run_drive_sync_all,
        trigger=IntervalTrigger(minutes=2),
        id="drive_sync",
        replace_existing=True,
    )
    scheduler.add_job(
        run_sla_check,
        trigger=IntervalTrigger(minutes=5),
        id="sla_check",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler started")


def shutdown_scheduler():
    scheduler.shutdown()


async def run_drive_sync_all():
    """Sync all active Google Drive connectors."""
    from app.db.session import AsyncSessionLocal
    from app.models import Connector
    from sqlalchemy import select
    
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Connector).where(Connector.status.in_(["connected", "running"]), Connector.type == "google_drive")
        )
        connectors = result.scalars().all()
    
    for connector in connectors:
        try:
            from app.workers.drive_sync import sync_google_drive_connector
            await sync_google_drive_connector(connector.id)
        except Exception as e:
            logger.error(f"Drive sync failed for {connector.id}: {e}")


async def run_sla_check():
    """Check SLA deadlines and send reminders."""
    from app.db.session import AsyncSessionLocal
    from app.models import ExceptionCase
    from app.agents.communication import send_case_notification
    from sqlalchemy import select
    from datetime import datetime, timedelta
    
    async with AsyncSessionLocal() as db:
        now = datetime.utcnow()
        warning_threshold = now + timedelta(hours=24)
        
        result = await db.execute(
            select(ExceptionCase).where(
                ExceptionCase.status.in_(["open", "notified", "under_review"]),
                ExceptionCase.sla_deadline <= warning_threshold,
                ExceptionCase.sla_deadline > now,
            )
        )
        near_sla_cases = result.scalars().all()
        
        for case in near_sla_cases:
            logger.info(f"SLA warning for case {case.case_number}")
        
        # Find breached SLAs
        breached = await db.execute(
            select(ExceptionCase).where(
                ExceptionCase.status.in_(["open", "notified"]),
                ExceptionCase.sla_deadline < now,
            )
        )
        for case in breached.scalars().all():
            if case.severity in ("critical", "high"):
                case.status = "escalated"
                logger.info(f"Auto-escalated case {case.case_number} due to SLA breach")
        
        await db.commit()


if __name__ == "__main__":
    asyncio.run(asyncio.get_event_loop().run_forever())
