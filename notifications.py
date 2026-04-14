"""
PlanWatch — Notifications
Sends alerts via email (SMTP/SendGrid) and/or Slack webhooks when:
  - A new application is shortlisted
  - A tracked application changes status
  - A decision is issued
"""

import json
import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import httpx

from config import NotificationSettings

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, settings: NotificationSettings):
        self.s = settings
        # Allow env var overrides
        self.s.smtp_password  = os.getenv("SMTP_PASSWORD",  self.s.smtp_password)
        self.s.slack_webhook_url = os.getenv("SLACK_WEBHOOK_URL", self.s.slack_webhook_url)

    async def send_new_application(self, app) -> None:
        subject = f"[PlanWatch] New shortlisted application — {app.reference}"
        body_html = self._render_new_app_html(app)
        body_text = self._render_new_app_text(app)
        slack_msg  = self._render_new_app_slack(app)
        await self._dispatch(subject, body_html, body_text, slack_msg)

    async def send_status_change(self, app) -> None:
        subject = f"[PlanWatch] Status update — {app.reference} → {app.status.value.upper()}"
        body_html = self._render_status_change_html(app)
        body_text = self._render_status_change_text(app)
        slack_msg  = self._render_status_change_slack(app)
        await self._dispatch(subject, body_html, body_text, slack_msg)

    async def send_decision(self, app) -> None:
        emoji = "✅" if "approved" in app.status.value else "❌"
        subject = f"[PlanWatch] Decision {emoji} — {app.reference} {app.status.value.upper()}"
        body_html = self._render_decision_html(app)
        body_text = self._render_decision_text(app)
        slack_msg  = self._render_decision_slack(app)
        await self._dispatch(subject, body_html, body_text, slack_msg)

    # ── Dispatch ──────────────────────────────────────────────────────────────
    async def _dispatch(self, subject: str, body_html: str, body_text: str, slack_msg: dict) -> None:
        if self.s.email_enabled and self.s.smtp_password:
            self._send_email(subject, body_html, body_text)
        if self.s.slack_enabled and self.s.slack_webhook_url:
            await self._send_slack(slack_msg)

    def _send_email(self, subject: str, body_html: str, body_text: str) -> None:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"]    = "planwatch@yourcompany.com"
            msg["To"]      = ", ".join(self.s.email_recipients)
            msg.attach(MIMEText(body_text, "plain"))
            msg.attach(MIMEText(body_html, "html"))

            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port) as srv:
                srv.ehlo()
                srv.starttls()
                srv.login(self.s.smtp_user, self.s.smtp_password)
                srv.sendmail(msg["From"], self.s.email_recipients, msg.as_string())
            log.info("Email sent: %s", subject)
        except Exception as e:
            log.error("Email failed: %s", e)

    async def _send_slack(self, payload: dict) -> None:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(self.s.slack_webhook_url, json=payload)
                resp.raise_for_status()
            log.info("Slack notification sent")
        except Exception as e:
            log.error("Slack failed: %s", e)

    # ── Renderers ─────────────────────────────────────────────────────────────
    def _render_new_app_html(self, app) -> str:
        return f"""
        <html><body style="font-family:sans-serif;max-width:600px;margin:0 auto;padding:20px">
        <h2 style="color:#185FA5">New Shortlisted Application</h2>
        <table style="width:100%;border-collapse:collapse">
          <tr><td style="padding:6px 0;color:#888;width:140px">Reference</td><td><strong>{app.reference}</strong></td></tr>
          <tr><td style="padding:6px 0;color:#888">LPA</td><td>{app.council_name}</td></tr>
          <tr><td style="padding:6px 0;color:#888">Address</td><td>{app.address}</td></tr>
          <tr><td style="padding:6px 0;color:#888">Description</td><td>{app.description}</td></tr>
          <tr><td style="padding:6px 0;color:#888">Use class</td><td>{app.use_class or "—"}</td></tr>
          <tr><td style="padding:6px 0;color:#888">Status</td><td>{app.status.value}</td></tr>
          <tr><td style="padding:6px 0;color:#888">Validated</td><td>{app.date_validated or "—"}</td></tr>
          <tr><td style="padding:6px 0;color:#888">Target date</td><td>{app.target_date or "—"}</td></tr>
        </table>
        <p><a href="{app.source_url}" style="color:#185FA5">View on council portal →</a></p>
        </body></html>"""

    def _render_new_app_text(self, app) -> str:
        return (
            f"NEW SHORTLISTED APPLICATION\n{'='*40}\n"
            f"Reference:   {app.reference}\n"
            f"LPA:         {app.council_name}\n"
            f"Address:     {app.address}\n"
            f"Description: {app.description}\n"
            f"Use class:   {app.use_class or '—'}\n"
            f"Status:      {app.status.value}\n"
            f"URL:         {app.source_url}\n"
        )

    def _render_new_app_slack(self, app) -> dict:
        return {
            "blocks": [
                {"type": "header", "text": {"type": "plain_text", "text": "New shortlisted application"}},
                {"type": "section", "fields": [
                    {"type": "mrkdwn", "text": f"*Reference*\n{app.reference}"},
                    {"type": "mrkdwn", "text": f"*LPA*\n{app.council_name}"},
                    {"type": "mrkdwn", "text": f"*Use class*\n{app.use_class or '—'}"},
                    {"type": "mrkdwn", "text": f"*Status*\n{app.status.value}"},
                ]},
                {"type": "section", "text": {"type": "mrkdwn", "text": f"*Description*\n{app.description[:200]}"}},
                {"type": "actions", "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": "View on portal"},
                     "url": app.source_url}
                ]},
            ]
        }

    def _render_status_change_html(self, app) -> str:
        colour = "#1D9E75" if "approved" in app.status.value else (
                  "#E24B4A" if "refused" in app.status.value else "#378ADD")
        return f"""
        <html><body style="font-family:sans-serif;max-width:600px;margin:0 auto;padding:20px">
        <h2 style="color:{colour}">Status Update — {app.status.value.upper()}</h2>
        <p><strong>{app.reference}</strong> · {app.council_name}</p>
        <p>{app.address}</p>
        <p style="color:#666">{app.description[:200]}…</p>
        <p><a href="{app.source_url}" style="color:#185FA5">View on portal →</a></p>
        </body></html>"""

    def _render_status_change_text(self, app) -> str:
        return (
            f"STATUS UPDATE: {app.status.value.upper()}\n"
            f"Reference: {app.reference} | {app.council_name}\n"
            f"Address:   {app.address}\n"
            f"URL:       {app.source_url}\n"
        )

    def _render_status_change_slack(self, app) -> dict:
        return {
            "text": f"*Status update* — {app.reference} is now *{app.status.value.upper()}*\n{app.council_name} · {app.address}"
        }

    def _render_decision_html(self, app) -> str:
        return self._render_status_change_html(app)

    def _render_decision_text(self, app) -> str:
        return self._render_status_change_text(app)

    def _render_decision_slack(self, app) -> dict:
        return self._render_status_change_slack(app)
