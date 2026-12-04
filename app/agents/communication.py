"""
Communication Agent
Sends contextualized notifications via email and Slack.
Validates buyer responses against policy via RAG.
"""
import httpx
from datetime import datetime
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings


EMAIL_TEMPLATE = """
Subject: [PROCUREMENT ALERT] Exception Case {case_number} - {severity} Severity

Dear Procurement Buyer,

An exception has been detected in your procurement portfolio requiring your immediate attention.

CASE DETAILS:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Case ID:       {case_number}
Severity:      {severity}
Anomaly Type:  {anomaly_type}
PO Number:     {po_number}
SLA Deadline:  {sla_deadline}

ANOMALY SUMMARY:
{root_cause}

RECOMMENDED ACTION:
{recommended_action}

EVIDENCE:
{evidence_summary}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Please log in to the Spend Exception Platform to review and respond:
http://localhost:3000/cases/{case_id}

This is an automated message from the Autonomous Spend Exception Management Agent.
"""

SLACK_TEMPLATE = {
    "blocks": [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "🚨 Procurement Exception Detected"}
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": "*Case:*\n{case_number}"},
                {"type": "mrkdwn", "text": "*Severity:*\n{severity}"},
                {"type": "mrkdwn", "text": "*Type:*\n{anomaly_type}"},
                {"type": "mrkdwn", "text": "*SLA:*\n{sla_deadline}"},
            ]
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*Root Cause:*\n{root_cause}"}
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Review Case"},
                    "url": "http://localhost:3000/cases/{case_id}",
                    "style": "danger"
                }
            ]
        }
    ]
}


async def send_case_notification(db: AsyncSession, case) -> bool:
    """Send notification for a new exception case."""
    from app.models import Notification, PurchaseOrder, User, EmailLog

    # Get PO details
    po_result = await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == case.po_id))
    po = po_result.scalar_one_or_none()
    po_number = po.po_number if po else "N/A"

    evidence_summary = _format_evidence(case.evidence_json or {})

    # Create notification record
    notification = Notification(
        case_id=case.id,
        channel="email",
        subject=f"[PROCUREMENT ALERT] {case.case_number} - {case.severity.upper()} Severity",
        body=EMAIL_TEMPLATE.format(
            case_number=case.case_number,
            severity=case.severity.upper(),
            anomaly_type=case.anomaly_type.replace("_", " ").title(),
            po_number=po_number,
            sla_deadline=case.sla_deadline.strftime("%Y-%m-%d %H:%M UTC") if case.sla_deadline else "N/A",
            root_cause=case.root_cause or "",
            recommended_action=case.recommended_action or "",
            evidence_summary=evidence_summary,
            case_id=case.id,
        ),
        status="sent",
        sent_at=datetime.utcnow(),
    )
    db.add(notification)

    # Check conditions: Price deviation > 10%, PO/PR ageing, spend spike, duplicate PO
    target_anomalies = [
        "price_deviation",
        "po_ageing",
        "pr_ageing",
        "spend_spike",
        "duplicate_po"
    ]

    email_sent = False
    if case.anomaly_type in target_anomalies:
        # Fetch emails of users with role_id in (3, 4, 5)
        user_result = await db.execute(
            select(User.username).where(User.role_id.in_([3, 4, 5]))
        )
        recipients = user_result.scalars().all()
        
        if recipients:
            for recipient in recipients:
                sent = await _send_email(notification.subject, notification.body, to=recipient)
                if sent:
                    email_sent = True
                    # Insert to EmailLog table for UI display
                    log = EmailLog(
                        recipient=recipient,
                        topic=notification.subject,
                        body=notification.body,
                        sent_at=datetime.utcnow()
                    )
                    db.add(log)
        else:
            # Fallback to default SMTP user if no users matching roles 3, 4, 5
            email_sent = await _send_email(notification.subject, notification.body)
            if email_sent:
                log = EmailLog(
                    recipient=settings.SMTP_USER or "manager@spend.ai",
                    topic=notification.subject,
                    body=notification.body,
                    sent_at=datetime.utcnow()
                )
                db.add(log)
    else:
        # For any other anomaly types, fall back to default
        email_sent = await _send_email(notification.subject, notification.body)
        if email_sent:
            log = EmailLog(
                recipient=settings.SMTP_USER or "manager@spend.ai",
                topic=notification.subject,
                body=notification.body,
                sent_at=datetime.utcnow()
            )
            db.add(log)

    # Try Slack
    if settings.SLACK_WEBHOOK_URL:
        await _send_slack(case, po_number, evidence_summary)

    notification.status = "sent" if email_sent else "failed"
    
    # Update case status
    case.status = "notified"
    
    return email_sent


async def _send_email(subject: str, body: str, to: str = None) -> bool:
    """Send email via SMTP."""
    recipient = to or settings.SMTP_USER
    if not settings.SMTP_USER:
        print(f"[Email Mock] Would send to {recipient}: {subject[:60]}...")
        return True
    
    try:
        import aiosmtplib
        from email.mime.text import MIMEText
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = settings.SMTP_USER
        msg["To"] = recipient

        await aiosmtplib.send(
            msg,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USER,
            password=settings.SMTP_PASS,
            start_tls=True,
        )
        print(f"[SMTP Success] Email successfully sent to: {recipient} (Subject: {subject[:50]})")
        return True
    except Exception as e:
        print(f"[SMTP Error] Email send error to {recipient}: {e}")
        return False


async def _send_slack(case, po_number: str, evidence_summary: str) -> bool:
    """Send Slack webhook notification."""
    try:
        payload = {
            "text": f"🚨 Exception Case {case.case_number} - {case.severity.upper()}",
            "blocks": [
                {
                    "type": "header",
                    "text": {"type": "plain_text", "text": f"🚨 {case.case_number} — {case.severity.upper()} Severity"}
                },
                {
                    "type": "section",
                    "fields": [
                        {"type": "mrkdwn", "text": f"*Type:*\n{case.anomaly_type.replace('_', ' ').title()}"},
                        {"type": "mrkdwn", "text": f"*PO:*\n{po_number}"},
                    ]
                },
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"*Root Cause:*\n{case.root_cause or 'See platform for details'}"}
                },
            ]
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(settings.SLACK_WEBHOOK_URL, json=payload)
        return True
    except Exception as e:
        print(f"Slack error: {e}")
        return False


def _format_evidence(evidence: dict) -> str:
    if not evidence:
        return "No evidence data available."
    lines = []
    for k, v in evidence.items():
        lines.append(f"  {k.replace('_', ' ').title()}: {v}")
    return "\n".join(lines)
