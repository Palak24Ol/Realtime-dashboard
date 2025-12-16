import os, httpx, smtplib
from email.message import EmailMessage

SLACK_WEBHOOK = os.environ.get('SLACK_WEBHOOK')
SMTP_FROM = os.environ.get('SMTP_FROM')
SMTP_PASS = os.environ.get('SMTP_PASS')
SMTP_HOST = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
SMTP_PORT = int(os.environ.get('SMTP_PORT', 587))

async def notify_slack(text: str):
    if not SLACK_WEBHOOK:
        return
    async with httpx.AsyncClient() as c:
        await c.post(SLACK_WEBHOOK, json={'text': text})

def send_email(to: str, subject: str, body: str):
    if not SMTP_FROM or not SMTP_PASS:
        return
    msg = EmailMessage()
    msg['From'] = SMTP_FROM
    msg['To'] = to
    msg['Subject'] = subject
    msg.set_content(body)
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
        s.starttls()
        s.login(SMTP_FROM, SMTP_PASS)
        s.send_message(msg)
