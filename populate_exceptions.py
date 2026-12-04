import requests
import json
from app.core.database import SessionLocal
from app.models import models
from app.core.config import settings

MISTRAL_API_KEY = settings.MISTRAL_API_KEY
MISTRAL_URL = settings.MISTRAL_URL
MODEL_NAME = settings.MODEL_NAME

def generate_ai_solution(vendor, invoice_diff, history_diff, label):
    prompt = f"""
    You are an AI Procurement Advisor. 
    An exception has been detected for vendor {vendor}.
    Label: {label}
    Invoice Discrepancy: {invoice_diff}
    History Discrepancy: {history_diff}

    Provide a concise 1-2 sentence solution or recommended action for the procurement manager.
    Do not include greetings. Just provide the direct recommendation.
    """
    payload = {
        "model": MODEL_NAME,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2
    }
    headers = {
        "Authorization": f"Bearer {MISTRAL_API_KEY}",
        "Content-Type": "application/json"
    }
    try:
        response = requests.post(MISTRAL_URL, headers=headers, json=payload, timeout=30)
        return response.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"Error calling Mistral for {vendor}: {e}")
        return "Review the recent invoices and negotiate the pricing immediately."

def populate_exceptions():
    db = SessionLocal()
    try:
        # Clear existing
        db.query(models.ExceptionCase).delete()
        db.query(models.EmailLog).delete()
        
        # Hardcode some dummy exceptions for demonstration
        exceptions_data = [
            {
                "vendor_name": "Tech Corp Pvt Ltd",
                "invoice_diff": "+25% increase compared to last 3 months average.",
                "history_diff": "Volume dropped by 10% but total amount increased.",
                "label": "Price Spike"
            },
            {
                "vendor_name": "Global Supplies Inc",
                "invoice_diff": "Multiple invoices generated on same date for similar amounts.",
                "history_diff": "Usually ships once a month, now 3 times a week.",
                "label": "Duplicate / High Frequency"
            },
            {
                "vendor_name": "ABC Logistics",
                "invoice_diff": "Amount is 40% lower than standard contracted rate.",
                "history_diff": "Missing required safety items in recent orders.",
                "label": "Quality / Contract Breach"
            }
        ]

        for ed in exceptions_data:
            print(f"Processing exception for {ed['vendor_name']}...")
            solution = generate_ai_solution(
                ed['vendor_name'], ed['invoice_diff'], ed['history_diff'], ed['label']
            )

            # Insert Exception
            new_exception = models.ExceptionCase(
                vendor_name=ed['vendor_name'],
                invoice_diff=ed['invoice_diff'],
                history_diff=ed['history_diff'],
                label=ed['label'],
                ai_solution=solution,
                is_emailed=1
            )
            db.add(new_exception)

            # Insert Auto-Email Log
            email_body = f"Exception Detected for {ed['vendor_name']}\nLabel: {ed['label']}\nInvoice Diff: {ed['invoice_diff']}\nHistory Diff: {ed['history_diff']}\n\nAI Solution: {solution}"
            new_email = models.EmailLog(
                recipient="manager@spend.ai",
                topic=f"Exception Alert: {ed['vendor_name']} ({ed['label']})",
                body=email_body
            )
            db.add(new_email)

        db.commit()
        print("Successfully populated exceptions and email logs.")
    finally:
        db.close()

if __name__ == "__main__":
    populate_exceptions()
