from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from typing import Optional, List
from pydantic import BaseModel
from datetime import datetime

from app.db.session import get_db
from app.core.security import get_current_user
from app.models import ExceptionCase, Vendor, PurchaseOrder, AuditLog, User

router = APIRouter()


class CaseResponse(BaseModel):
    id: str
    case_number: str
    anomaly_type: str
    severity: str
    status: str
    ai_reasoning: Optional[str]
    root_cause: Optional[str]
    recommended_action: Optional[str]
    evidence_json: Optional[dict]
    sla_deadline: Optional[datetime]
    buyer_response: Optional[str]
    created_at: datetime
    updated_at: Optional[datetime]
    vendor_name: Optional[str] = None
    po_number: Optional[str] = None

    class Config:
        from_attributes = True


@router.get("/", response_model=dict)
async def list_cases(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    severity: Optional[str] = None,
    status: Optional[str] = None,
    anomaly_type: Optional[str] = None,
    search: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = select(ExceptionCase).order_by(desc(ExceptionCase.created_at))
    
    if severity:
        query = query.where(ExceptionCase.severity == severity)
    if status:
        query = query.where(ExceptionCase.status == status)
    if anomaly_type:
        query = query.where(ExceptionCase.anomaly_type == anomaly_type)
    if search:
        query = query.where(ExceptionCase.case_number.ilike(f"%{search}%"))

    count_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = count_result.scalar()

    query = query.offset((page - 1) * per_page).limit(per_page)
    result = await db.execute(query)
    cases = result.scalars().all()

    items = []
    for case in cases:
        vendor_name = None
        po_number = None
        if case.vendor_id:
            v_res = await db.execute(select(Vendor).where(Vendor.id == case.vendor_id))
            vendor = v_res.scalar_one_or_none()
            vendor_name = vendor.name if vendor else None
        if case.po_id:
            po_res = await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == case.po_id))
            po = po_res.scalar_one_or_none()
            po_number = po.po_number if po else None
        
        items.append({
            "id": case.id,
            "case_number": case.case_number,
            "anomaly_type": case.anomaly_type,
            "severity": case.severity,
            "status": case.status,
            "ai_reasoning": case.ai_reasoning,
            "root_cause": case.root_cause,
            "recommended_action": case.recommended_action,
            "evidence_json": case.evidence_json,
            "sla_deadline": case.sla_deadline,
            "buyer_response": case.buyer_response,
            "created_at": case.created_at,
            "updated_at": case.updated_at,
            "vendor_name": vendor_name,
            "po_number": po_number,
        })

    return {"items": items, "total": total, "page": page, "per_page": per_page, "pages": (total + per_page - 1) // per_page}


@router.get("/{case_id}", response_model=dict)
async def get_case(case_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    result = await db.execute(select(ExceptionCase).where(ExceptionCase.id == case_id))
    case = result.scalar_one_or_none()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    
    vendor_name = None
    po_number = None
    if case.vendor_id:
        v = await db.execute(select(Vendor).where(Vendor.id == case.vendor_id))
        vendor = v.scalar_one_or_none()
        vendor_name = vendor.name if vendor else None
    if case.po_id:
        p = await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == case.po_id))
        po = p.scalar_one_or_none()
        po_number = po.po_number if po else None

    return {
        "id": case.id, "case_number": case.case_number, "anomaly_type": case.anomaly_type,
        "severity": case.severity, "status": case.status, "ai_reasoning": case.ai_reasoning,
        "root_cause": case.root_cause, "recommended_action": case.recommended_action,
        "evidence_json": case.evidence_json, "sla_deadline": case.sla_deadline,
        "buyer_response": case.buyer_response, "created_at": case.created_at,
        "updated_at": case.updated_at, "vendor_name": vendor_name, "po_number": po_number,
    }


@router.patch("/{case_id}/status")
async def update_case_status(
    case_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(ExceptionCase).where(ExceptionCase.id == case_id))
    case = result.scalar_one_or_none()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    
    old_status = case.status
    new_status = body.get("status")
    buyer_response = body.get("buyer_response")
    
    if new_status:
        case.status = new_status
    if buyer_response:
        case.buyer_response = buyer_response
    if new_status == "closed":
        case.closed_at = datetime.utcnow()
    
    log = AuditLog(
        actor_id=current_user.id,
        actor_type="user",
        action="update_case_status",
        entity_type="case",
        entity_id=case_id,
        old_value={"status": old_status},
        new_value={"status": new_status},
    )
    db.add(log)
    await db.commit()
    return {"success": True, "status": case.status}


@router.post("/{case_id}/respond")
async def submit_buyer_response(
    case_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Submit buyer justification and trigger RAG validation."""
    from app.agents.rag_agent import validate_justification_with_rag
    
    result = await db.execute(select(ExceptionCase).where(ExceptionCase.id == case_id))
    case = result.scalar_one_or_none()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    
    justification = body.get("justification", "")
    case.buyer_response = justification
    case.status = "under_review"
    
    # Validate with RAG
    validation = await validate_justification_with_rag(
        justification,
        f"Anomaly: {case.anomaly_type}, Severity: {case.severity}, Root cause: {case.root_cause}"
    )
    
    # Auto-close low/medium if valid
    if validation.get("valid") and case.severity in ("low", "medium"):
        case.status = "closed"
        case.closed_at = datetime.utcnow()
    
    await db.commit()
    return {
        "success": True,
        "validation": validation,
        "new_status": case.status,
        "auto_closed": case.status == "closed",
    }
