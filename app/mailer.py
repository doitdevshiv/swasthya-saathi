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

    # 1. Option A: Brevo REST API (over HTTPS Port 443 - works on Render Free Tier and sends to ANY email)
    if config.BREVO_API_KEY:
        try:
            sender_email = config.SMTP_FROM or config.SMTP_USER or "shivxmu@gmail.com"
            res = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": config.BREVO_API_KEY,
                    "Content-Type": "application/json",
                    "Accept": "application/json"
                },
                json={
                    "sender": {"name": config.SMTP_FROM_NAME, "email": sender_email},
                    "to": [{"email": clean_email, "name": name}],
                    "subject": subject,
                    "htmlContent": html_content,
                    "textContent": text_content
                },
                timeout=8.0
            )
            if res.status_code in (200, 201):
                logger.info("OTP email successfully sent via Brevo API to %s", clean_email)
                return True, "Email sent successfully via Brevo API."
            else:
                try:
                    res_json = res.json()
                    err_msg = res_json.get("message", res.text)
                except Exception:
                    err_msg = res.text or f"Status {res.status_code}"
                logger.warning("Brevo API delivery failed for %s (%s): %s", clean_email, res.status_code, err_msg)
        except Exception as e:
            logger.warning("Brevo API network error for %s: %s", clean_email, e)

    # 2. Option B: Primary SMTP (Google Gmail App Password, Outlook - works locally; blocked on Render Free Tier)
    smtp_err_note = ""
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
                with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, context=context, timeout=6) as server:
                    server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                    server.sendmail(config.SMTP_USER, [clean_email], msg.as_string())
            else:
                with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=6) as server:
                    server.ehlo()
                    context = ssl.create_default_context()
                    server.starttls(context=context)
                    server.ehlo()
                    server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                    server.sendmail(config.SMTP_USER, [clean_email], msg.as_string())

            logger.info("OTP email successfully dispatched via Gmail SMTP to %s", clean_email)
            return True, "Email sent successfully via Gmail SMTP."
        except Exception as e:
            smtp_err_note = str(e)
            logger.warning("SMTP delivery failed for %s (%s). Attempting API fallback...", clean_email, e)

    # 3. Option C: Resend API (Fallback over HTTPS Port 443)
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
                timeout=8.0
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
                if "only send testing emails to your own email address" in (err_msg or "").lower():
                    return False, f"Resend Free Tier sandbox limitation: cannot deliver to {clean_email}. (Render Free Tier blocks outbound Gmail SMTP ports 587/465)."
                return False, f"Resend API: {err_msg}"
        except Exception as e:
            logger.error("Error sending email via Resend API: %s", e)
            return False, f"Resend network error: {str(e)}"

    # If neither succeeded
    logger.warning("No email provider succeeded. Email to %s not dispatched.", clean_email)
    if smtp_err_note and ("timed out" in smtp_err_note.lower() or "timeout" in smtp_err_note.lower()):
        return False, "Render Free Tier firewall blocks outbound SMTP ports 587 and 465 (connection timed out). To send to any recipient on Render, please use an HTTPS-based email provider like Brevo or upgrade Render."
    return False, f"Email delivery failed ({smtp_err_note or 'no email credentials configured'})."
