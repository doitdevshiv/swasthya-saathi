"""Email dispatch service for password reset verification codes (OTP) and system alerts."""
import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Tuple

import httpx

from . import config

logger = logging.getLogger("swasthya_saathi.mailer")


def send_otp_email(to_email: str, recipient_name: str, otp: str) -> Tuple[bool, str]:
    """
    Sends a 6-digit OTP verification email for password reset.
    Supports SMTP (Gmail, Outlook, custom SMTP) and Resend API.
    """
    clean_email = (to_email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        return False, "Invalid destination email address."

    name = recipient_name.strip() if recipient_name else "Swasthya Saathi User"
    subject = f"Swasthya Saathi - Password Reset Verification Code: {otp}"

    html_content = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; margin: 0; padding: 24px; color: #1e293b; }}
    .container {{ max-width: 560px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); }}
    .header {{ background: linear-gradient(135deg, #0D6B57 0%, #10B981 100%); padding: 28px 24px; text-align: center; color: #ffffff; }}
    .header h1 {{ margin: 0; font-size: 22px; font-weight: 700; letter-spacing: -0.5px; }}
    .header p {{ margin: 6px 0 0 0; font-size: 13px; opacity: 0.9; }}
    .body {{ padding: 32px 28px; line-height: 1.6; font-size: 15px; }}
    .otp-box {{ background: #f0fdf4; border: 2px dashed #059669; border-radius: 10px; padding: 20px; text-align: center; margin: 24px 0; }}
    .otp-code {{ font-size: 36px; font-weight: 800; letter-spacing: 8px; color: #065f46; font-family: monospace; display: inline-block; }}
    .expiry {{ font-size: 13px; color: #047857; margin-top: 8px; font-weight: 600; }}
    .warning {{ background: #fff1f2; border-left: 4px solid #f43f5e; padding: 12px 16px; border-radius: 4px; font-size: 13px; color: #9f1239; margin: 20px 0; }}
    .footer {{ background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 20px; text-align: center; font-size: 12px; color: #64748b; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>🩺 Swasthya Saathi</h1>
      <p>Healthcare & Telemedicine Platform · Security Verification</p>
    </div>
    <div class="body">
      <p>Hello <b>{name}</b>,</p>
      <p>We received a request to reset the password for your Swasthya Saathi account. Please use the following 6-digit One-Time Password (OTP) to complete your verification:</p>
      
      <div class="otp-box">
        <div class="otp-code">{otp}</div>
        <div class="expiry">⏱️ Valid for 15 minutes only</div>
      </div>
      
      <p>Enter this verification code on the password reset page along with your new password.</p>
      
      <div class="warning">
        <strong>⚠️ Security Notice:</strong> If you did not request this password reset, please ignore this email. Your current password will remain unchanged and your account is secure. Never share this OTP with anyone, including hospital staff or support.
      </div>
      
      <p style="margin-top: 24px; font-size: 14px; color: #475569;">
        Warm regards,<br>
        <strong>Swasthya Saathi Security Team</strong>
      </p>
    </div>
    <div class="footer">
      This is an automated security transmission. Please do not reply directly to this email.<br>
      Emergency Contact: emergency@swasthyasaathi.in | Support: shivxmu@gmail.com
    </div>
  </div>
</body>
</html>
"""

    text_content = f"""Swasthya Saathi - Password Reset Verification

Hello {name},

We received a request to reset your Swasthya Saathi account password.

Your 6-Digit OTP Verification Code: {otp}
(This code is valid for 15 minutes)

If you did not request this password reset, please ignore this message. Your account remains completely secure.

Regards,
Swasthya Saathi Security Team
"""

    # 1. Option A: Primary SMTP (Google Gmail App Password, Outlook, AWS SES) - sends to ANY email
    if config.SMTP_USER and config.SMTP_PASSWORD:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{config.SMTP_FROM_NAME} <{config.SMTP_USER}>"
            msg["To"] = clean_email

            msg.attach(MIMEText(text_content, "plain"))
            msg.attach(MIMEText(html_content, "html"))

            if config.SMTP_PORT == 465:
                context = ssl.create_default_context()
                with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, context=context, timeout=12) as server:
                    server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                    server.sendmail(config.SMTP_USER, [clean_email], msg.as_string())
            else:
                with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=12) as server:
                    server.ehlo()
                    context = ssl.create_default_context()
                    server.starttls(context=context)
                    server.ehlo()
                    server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                    server.sendmail(config.SMTP_USER, [clean_email], msg.as_string())

            logger.info("OTP email successfully dispatched via Gmail SMTP to %s", clean_email)
            return True, "Email sent successfully via Gmail SMTP."
        except Exception as e:
            logger.warning("SMTP delivery failed for %s (%s). Attempting Resend fallback...", clean_email, e)

    # 2. Option B: Resend API (Fallback or standalone)
    if config.RESEND_API_KEY:
        try:
            from_addr = "Swasthya Saathi <onboarding@resend.dev>"
            res = httpx.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {config.RESEND_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "from": from_addr,
                    "to": [clean_email],
                    "subject": subject,
                    "html": html_content,
                    "text": text_content
                },
                timeout=10.0
            )
            if res.status_code in (200, 201):
                logger.info("OTP email successfully sent via Resend to %s", clean_email)
                return True, "Email sent successfully via Resend API."
            else:
                try:
                    res_json = res.json()
                    err_msg = res_json.get("message", res.text)
                except Exception:
                    err_msg = res.text or f"Status {res.status_code}"
                logger.error("Resend API failed (%s): %s", res.status_code, err_msg)
                return False, f"Resend API: {err_msg}"
        except Exception as e:
            logger.error("Error sending email via Resend API: %s", e)
            return False, f"Resend network error: {str(e)}"

    # If neither succeeded
    logger.warning("No email provider succeeded. Email to %s not dispatched.", clean_email)
    return False, "Email delivery failed. Please check SMTP or Resend credentials in .env."
    return False, "Email provider not yet configured. Please configure SMTP or Resend credentials in .env."
