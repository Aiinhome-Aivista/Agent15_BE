import asyncio
import sys
from app.agents.communication import _send_email
from app.core.config import settings

async def main():
    if len(sys.argv) < 2:
        print("Usage: python test_email_sending.py <your_real_email_address>")
        print("Example: python test_email_sending.py your_email@gmail.com")
        sys.exit(1)
        
    recipient = sys.argv[1]
    subject = "[TEST ALERT] Autonomous Spend Guard Email Test"
    body = f"""Hello,

This is a test notification from your Spend Exception Platform to verify that SMTP email alerts are configured and working correctly.

SMTP Config Details:
- SMTP Host: {settings.SMTP_HOST}
- SMTP Port: {settings.SMTP_PORT}
- Sender: {settings.SMTP_USER}

If you are reading this email, the SMTP pipeline is working perfectly!
"""

    print(f"Sending test email to: {recipient}...")
    print(f"Using SMTP User: {settings.SMTP_USER}")
    
    success = await _send_email(subject, body, to=recipient)
    if success:
        print("\n[SUCCESS] Email sent successfully. Please check your inbox (and spam folder).")
    else:
        print("\n[ERROR] Email sending failed. Please check the terminal output for SMTP errors.")

if __name__ == "__main__":
    asyncio.run(main())
