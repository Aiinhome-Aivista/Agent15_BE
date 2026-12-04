"""
Orchestrator Agent
Coordinates the full pipeline: Ingest → Detect → Triage → Case → Notify → Close
"""
import uuid
from datetime import datetime, timedelta
from typing import Dict, Any, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.agents.anomaly_detection import run_anomaly_detection
from app.agents.triage import triage_anomaly
from app.agents.communication import send_case_notification
from app.core.websocket_manager import ws_manager
from app.db.session import AsyncSessionLocal


async def process_uploaded_file(file_id: str):
    """Main pipeline entry point after file ingestion."""
    async with AsyncSessionLocal() as db:
        try:
            run_id = str(uuid.uuid4())
            await _log_agent(db, run_id, "orchestrator", "running")

            # Step 1: Detect anomalies
            await _log_agent(db, run_id, "anomaly_detection", "running")
            anomalies = await run_anomaly_detection(db, file_id)
            await _log_agent(db, run_id, "anomaly_detection", "success")

            # Step 2: Triage each anomaly
            await _log_agent(db, run_id, "triage", "running")
            cases_created = []
            for anomaly in anomalies:
                triage_result = await triage_anomaly(anomaly)
                
                if not triage_result.get("materiality", True):
                    continue  # Skip non-material exceptions

                case = await _create_exception_case(db, anomaly, triage_result)
                cases_created.append(case)
                
                # Broadcast to dashboard
                await ws_manager.broadcast("new_case", {
                    "id": case.id,
                    "case_number": case.case_number,
                    "severity": case.severity,
                    "anomaly_type": case.anomaly_type,
                    "status": case.status,
                })

            await _log_agent(db, run_id, "triage", "success")

            # Step 3: Send notifications for each case
            await _log_agent(db, run_id, "communication", "running")
            for case in cases_created:
                await send_case_notification(db, case)
            await _log_agent(db, run_id, "communication", "success")

            # Mark file as processed
            from app.models import UploadedFile
            result = await db.execute(select(UploadedFile).where(UploadedFile.id == file_id))
            uploaded_file = result.scalar_one_or_none()
            if uploaded_file:
                uploaded_file.processed = True
            
            await db.commit()
            await _log_agent(db, run_id, "orchestrator", "success")

            return {"cases_created": len(cases_created), "anomalies_detected": len(anomalies)}

        except Exception as e:
            await _log_agent(db, run_id, "orchestrator", "failed", str(e))
            await db.rollback()
            raise


async def _create_exception_case(db: AsyncSession, anomaly: Dict, triage: Dict):
    """Create an exception case record in the database."""
    from app.models import ExceptionCase, Vendor
    
    case_number = f"EXC-{datetime.utcnow().strftime('%Y%m%d')}-{str(uuid.uuid4())[:6].upper()}"
    
    # Determine SLA based on severity
    sla_map = {"critical": 1, "high": 3, "medium": 7, "low": 14}
    sla_days = sla_map.get(triage["severity"], 7)
    
    case = ExceptionCase(
        case_number=case_number,
        po_id=anomaly["po_id"],
        vendor_id=anomaly["vendor_id"],
        anomaly_type=anomaly["anomaly_type"],
        severity=triage["severity"],
        status="open",
        ai_reasoning=triage["ai_reasoning"],
        root_cause=triage["root_cause"],
        recommended_action=triage["recommended_action"],
        evidence_json=anomaly["evidence"],
        sla_deadline=datetime.utcnow() + timedelta(days=sla_days),
    )
    db.add(case)
    await db.flush()  # Get the ID

    # Update vendor risk score and flagged count
    result = await db.execute(select(Vendor).where(Vendor.id == anomaly["vendor_id"]))  # noqa
    vendor = result.scalar_one_or_none()
    if vendor:
        vendor.flagged_count = (vendor.flagged_count or 0) + 1
        vendor.last_flagged_at = datetime.utcnow()
        # Risk score: weighted by severity
        severity_weight = {"critical": 10, "high": 7, "medium": 4, "low": 1}
        vendor.risk_score = min(100, (vendor.risk_score or 0) + severity_weight.get(triage["severity"], 4))

    # Audit log
    from app.models import AuditLog
    log = AuditLog(
        actor_type="agent",
        action="create_exception_case",
        entity_type="case",
        entity_id=case.id,
        new_value={"case_number": case_number, "severity": triage["severity"]},
    )
    db.add(log)

    return case


async def _log_agent(db: AsyncSession, run_id: str, agent_name: str, status: str, error: str = None):
    from app.models import AgentExecutionLog
    log = AgentExecutionLog(
        run_id=run_id,
        agent_name=agent_name,
        status=status,
        error=error,
        started_at=datetime.utcnow(),
    )
    db.add(log)
    try:
        await db.flush()
    except Exception:
        pass
