from sqlalchemy.orm import Session
from app.models import models
from sqlalchemy import func
import asyncio
from datetime import datetime, date
from app.core.config import settings

def create_exception_and_notify(db: Session, vendor_name: str, label: str, invoice_diff: str, history_diff: str, ai_solution: str):
    """
    Creates an ExceptionCase record and triggers email notification 
    to users with role_id in (3, 4, 5), logging it to EmailLog.
    """
    # 1. Create ExceptionCase
    exc = models.ExceptionCase(
        vendor_name=vendor_name,
        invoice_diff=invoice_diff,
        history_diff=history_diff,
        label=label,
        ai_solution=ai_solution,
        is_emailed=1
    )
    db.add(exc)
    db.flush()

    # 2. Fetch recipients (role_id in 3, 4, 5)
    user_result = db.query(models.User.username).filter(models.User.role_id.in_([3, 4, 5])).all()
    recipients = [u[0] for u in user_result]

    subject = f"[PROCUREMENT EXCEPTION] {label} detected for {vendor_name}"
    body = f"""Hello,

A new procurement exception has been detected during data ingestion.

Details:
- Vendor: {vendor_name}
- Exception Label: {label}
- Invoice Difference: {invoice_diff}
- History Difference: {history_diff}

AI Solution / Recommendation:
{ai_solution}

Please log in to the Spend Exception Platform to review.
"""

    from app.agents.communication import _send_email

    # Try to get or create event loop
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    # 3. Send email to each recipient
    if recipients:
        for recipient in recipients:
            if loop.is_running():
                loop.create_task(_send_email(subject, body, to=recipient))
            else:
                loop.run_until_complete(_send_email(subject, body, to=recipient))

            # Log the email in EmailLog for Escalation UI
            log = models.EmailLog(
                recipient=recipient,
                topic=subject,
                body=body,
                sent_at=datetime.utcnow()
            )
            db.add(log)
    else:
        # Fallback to default SMTP user
        default_recipient = settings.SMTP_USER or "manager@spend.ai"
        if loop.is_running():
            loop.create_task(_send_email(subject, body, to=default_recipient))
        else:
            loop.run_until_complete(_send_email(subject, body, to=default_recipient))

        log = models.EmailLog(
            recipient=default_recipient,
            topic=subject,
            body=body,
            sent_at=datetime.utcnow()
        )
        db.add(log)


def run_all_rules(db: Session):
    """
    Runs the core anomaly detection rules against the database and creates alerts.
    """
    print("\n" + "="*50)
    print("[INFO] RUNNING ANOMALY DETECTION ENGINE...")
    
    new_alerts = 0

    # Rule 1: Missing GST or PAN (Compliance Risk)
    vendors = db.query(models.Vendor).filter(
        (models.Vendor.vPAN == None) | (models.Vendor.vGST == None)
    ).all()
    
    for v in vendors:
        exists = db.query(models.Alert).filter_by(description=f"Vendor {v.vname} is missing PAN or GST.").first()
        if not exists:
            alert = models.Alert(
                type="Compliance Risk",
                description=f"Vendor {v.vname} is missing PAN or GST.",
                severity="HIGH",
                status="OPEN"
            )
            db.add(alert)
            new_alerts += 1
            print(f"[HIGH] Compliance Risk: Vendor {v.vname} is missing PAN/GST.")
            
            # Create exception case and send emails
            create_exception_and_notify(
                db=db,
                vendor_name=v.vname,
                label="Compliance Risk",
                invoice_diff="N/A",
                history_diff="Vendor profile is missing PAN or GST registry.",
                ai_solution="Request the vendor to provide their PAN and GST registration immediately to comply with company tax policy."
            )

    # Rule 2: Duplicate Purchase Orders
    po_counts = db.query(
        models.PurchaseOrder.po_number, func.count(models.PurchaseOrder.id).label('count')
    ).group_by(models.PurchaseOrder.po_number).having(func.count(models.PurchaseOrder.id) > 1).all()

    for po in po_counts:
        exists = db.query(models.Alert).filter_by(description=f"Duplicate PO detected: {po.po_number}").first()
        if not exists:
            alert = models.Alert(
                type="Duplicate Document",
                description=f"Duplicate PO detected: {po.po_number}",
                severity="CRITICAL",
                status="OPEN"
            )
            db.add(alert)
            new_alerts += 1
            print(f"[CRITICAL] Duplicate PO detected: {po.po_number}")
            
            # Get vendor name
            po_record = db.query(models.PurchaseOrder).filter_by(po_number=po.po_number).first()
            vendor_name = po_record.vendor_name if po_record and po_record.vendor_name else "Unknown Vendor"

            # Create exception case and send emails
            create_exception_and_notify(
                db=db,
                vendor_name=vendor_name,
                label="Duplicate / High Frequency",
                invoice_diff="Duplicate PO number detected.",
                history_diff=f"Multiple purchase orders submitted with the same PO number: {po.po_number}",
                ai_solution="Verify with the purchasing team if multiple orders are required. Cancel any duplicate submissions."
            )

    # Rule 3: High Value Invoices without PO / Spend Spike
    high_invoices = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.total_amount > 50000).all()
    for inv in high_invoices:
        exists = db.query(models.Alert).filter_by(description=f"Unusually high invoice amount (₹{inv.total_amount}) from {inv.vname}").first()
        if not exists:
            alert = models.Alert(
                type="Spend Spike",
                description=f"Unusually high invoice amount (₹{inv.total_amount}) from {inv.vname}",
                severity="MEDIUM",
                status="OPEN"
            )
            db.add(alert)
            new_alerts += 1
            print(f"[MEDIUM] Spend Spike: Invoice {inv.master} for ₹{inv.total_amount}")

            # Create exception case and send emails
            create_exception_and_notify(
                db=db,
                vendor_name=inv.vname,
                label="Spend Spike",
                invoice_diff=f"Invoice amount ₹{inv.total_amount} exceeds ₹50,000 threshold.",
                history_diff="Unusually high billing amount detected without matching budget contract.",
                ai_solution="Request justifications from the buyer for this high-value invoice. Verify against standard pricing contracts."
            )

    # Rule 4: Price Deviation > 10%
    materials = db.query(models.Transaction.materials).distinct().all()
    for mat_tuple in materials:
        mat = mat_tuple[0]
        if not mat or mat == "General Goods":
            continue
        
        txs = db.query(models.Transaction).filter_by(materials=mat).all()
        rates = [float(tx.rate) for tx in txs if tx.rate and float(tx.rate) > 0]
        if len(rates) < 2:
            continue
        
        avg_rate = sum(rates) / len(rates)
        for tx in txs:
            if tx.rate and float(tx.rate) > avg_rate * 1.10:
                # Find vendor name
                vendor = db.query(models.Vendor).filter_by(id=tx.vname_id).first()
                vname = vendor.vname if vendor else "Unknown Vendor"
                
                desc_text = f"Price deviation > 10% detected for {mat} from {vname}: rate ₹{tx.rate} vs average ₹{avg_rate:.2f}"
                exists = db.query(models.Alert).filter_by(description=desc_text).first()
                if not exists:
                    alert = models.Alert(
                        type="Price Deviation",
                        description=desc_text,
                        severity="HIGH",
                        status="OPEN"
                    )
                    db.add(alert)
                    new_alerts += 1
                    
                    # Create exception case and send emails
                    deviation_pct = ((float(tx.rate) - avg_rate) / avg_rate) * 100
                    create_exception_and_notify(
                        db=db,
                        vendor_name=vname,
                        label="Price Spike",
                        invoice_diff=f"Rate ₹{tx.rate} is {deviation_pct:.1f}% higher than material average ₹{avg_rate:.2f}.",
                        history_diff=f"Price deviation detected for material: {mat}.",
                        ai_solution=f"Negotiate with {vname} to lower the rate of {mat} back to the baseline average."
                    )

    # Rule 5: PO Ageing beyond SLA (30 days)
    today = date.today()
    aged_pos = db.query(models.PurchaseOrder).all()
    for po in aged_pos:
        if po.delivery_date:
            days_open = (today - po.delivery_date).days
            if days_open > 30:
                desc_text = f"PO {po.po_number} is open beyond 30-day SLA ({days_open} days)"
                exists = db.query(models.Alert).filter_by(description=desc_text).first()
                if not exists:
                    alert = models.Alert(
                        type="PO Ageing",
                        description=desc_text,
                        severity="MEDIUM",
                        status="OPEN"
                    )
                    db.add(alert)
                    new_alerts += 1
                    
                    # Create exception case and send emails
                    create_exception_and_notify(
                        db=db,
                        vendor_name=po.vendor_name or "Unknown Vendor",
                        label="PO Ageing",
                        invoice_diff="N/A",
                        history_diff=desc_text,
                        ai_solution=f"Follow up with {po.vendor_name or 'vendor'} regarding delivery status of PO {po.po_number}."
                    )

    db.commit()
    print(f"[INFO] Anomaly Detection Complete. Generated {new_alerts} new alerts.")
    print("="*50 + "\n")
