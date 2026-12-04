from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.database import get_db
from app.models import models

router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"]
)

@router.get("/metrics")
def get_metrics(db: Session = Depends(get_db)):
    total_vendors = db.query(models.Vendor).count()
    total_invoices = db.query(models.PurchaseInvoice).count()
    total_po = db.query(models.PurchaseOrder).count()
    active_alerts = db.query(models.Alert).filter(models.Alert.status == "OPEN").count()
    
    # Calculate total spend
    spend = db.query(func.sum(models.PurchaseInvoice.total_amount)).scalar()
    total_spend = float(spend) if spend else 0.0

    return {
        "total_vendors": total_vendors,
        "total_invoices": total_invoices,
        "total_transactions": total_po,  # using PO as proxy
        "total_spend": total_spend,
        "active_alerts": active_alerts
    }

import json

@router.get("/vendor-trends")
def get_vendor_trends(db: Session = Depends(get_db)):
    insights = db.query(models.VendorInsight).all()
    result = []
    for insight in insights:
        spend = db.query(func.sum(models.PurchaseInvoice.total_amount)).filter(models.PurchaseInvoice.vname == insight.vname).scalar()
        total_spend = float(spend) if spend else 0.0
        
        result.append({
            "vname": insight.vname,
            "category": insight.category or "General Supply",
            "supply_history": insight.supply_history or "None",
            "volume": insight.volume or 0,
            "inr": total_spend,
            "periods": insight.periods or "N/A",
            "trend": insight.trend or "STABLE",
            "performance": insight.performance or "Stable",
            "insights": insight.insights or "No insights generated yet."
        })
    return result

@router.get("/vendor-trends/{vname}")
def get_vendor_trend_details(vname: str, db: Session = Depends(get_db)):
    insight = db.query(models.VendorInsight).filter(models.VendorInsight.vname == vname).first()
    if not insight:
        return {"error": "Vendor insights not found"}
        
    spend = db.query(func.sum(models.PurchaseInvoice.total_amount)).filter(models.PurchaseInvoice.vname == vname).scalar()
    total_spend = float(spend) if spend else 0.0
    
    details = {}
    if insight.details_json:
        try:
            details = json.loads(insight.details_json)
        except Exception:
            pass
            
    return {
        "vname": insight.vname,
        "category": insight.category or "General Supply",
        "supply_history": insight.supply_history or "None",
        "volume": insight.volume or 0,
        "inr": total_spend,
        "periods": insight.periods or "N/A",
        "trend": insight.trend or "STABLE",
        "performance": insight.performance or "Stable",
        "insights": insight.insights or "No insights generated yet.",
        "details": details
    }

@router.get("/purchase-trends")
def get_purchase_trends(db: Session = Depends(get_db)):
    insights = db.query(models.VendorInsight).all()
    result = []
    for insight in insights:
        details = {}
        if insight.details_json:
            try:
                details = json.loads(insight.details_json)
            except Exception:
                pass
                
        # Only include vendors that have at least some transaction history
        if not details.get("past_supply") and not details.get("present_supply") and not details.get("recent_orders"):
            continue
            
        past_list = [item for item in details.get("past_supply", []) if item and item != "None"]
        present_list = [item for item in details.get("present_supply", []) if item and item != "None"]
        past_items = ", ".join(past_list) if past_list else ""
        present_items = ", ".join(present_list) if present_list else ""
        
        if past_items and present_items:
            if past_items == present_items:
                purchase_history = f"Consistently supplied {past_items}."
            else:
                purchase_history = f"Previously supplied {past_items}, and is currently supplying {present_items}."
        elif past_items:
            purchase_history = f"Previously supplied {past_items}."
        elif present_items:
            purchase_history = f"Currently supplying {present_items}."
        else:
            purchase_history = "No transaction history recorded."

        result.append({
            "vname": insight.vname,
            "category": insight.category or "General Supply",
            "performance": insight.performance or "Stable",
            "volume": insight.volume or 0,
            "insights": insight.insights or "No insights generated yet.",
            "supply_history": insight.supply_history or "None",
            "sales_trend_pct": details.get("sales_trend_pct", 0),
            "purchase_history": purchase_history,
            "deviation": details.get("deviation", "No significant price deviation detected (rates are stable)."),
            "price_increases": details.get("price_increases", []),
            "price_decreases": details.get("price_decreases", []),
            "past_supply": past_list,
            "present_supply": present_list,
            "recent_spend": details.get("recent_spend", 0),
            "previous_spend": details.get("previous_spend", 0),
            "analysis_window": details.get("analysis_window", "12-24 months"),
            "recent_orders": details.get("recent_orders", []),
            "recent_invoices": details.get("recent_invoices", []),
            "previous_orders": details.get("previous_orders", []),
            "previous_invoices": details.get("previous_invoices", [])
        })
    return result

@router.get("/exceptions")
def get_exceptions(db: Session = Depends(get_db)):
    target_labels = [
        "Price Spike",
        "Duplicate / High Frequency",
        "Quality / Contract Breach",
        "Compliance Risk",
        "Spend Spike",
        "PO Ageing",
        "PR Ageing"
    ]
    exceptions = db.query(models.ExceptionCase).filter(
        models.ExceptionCase.label.in_(target_labels)
    ).order_by(models.ExceptionCase.created_at.desc()).all()
    
    return [{
        "id": exc.id,
        "vendor_name": exc.vendor_name,
        "invoice_diff": exc.invoice_diff,
        "history_diff": exc.history_diff,
        "label": exc.label,
        "ai_solution": exc.ai_solution,
        "is_emailed": bool(exc.is_emailed),
        "created_at": exc.created_at.isoformat() if exc.created_at else None
    } for exc in exceptions]

@router.get("/emails")
def get_emails(db: Session = Depends(get_db)):
    emails = db.query(models.EmailLog).order_by(models.EmailLog.sent_at.desc()).all()
    return [{
        "id": em.id,
        "recipient": em.recipient,
        "topic": em.topic,
        "body": em.body,
        "sent_at": em.sent_at.isoformat() if em.sent_at else None
    } for em in emails]

