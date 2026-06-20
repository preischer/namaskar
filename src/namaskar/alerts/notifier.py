"""Alert delivery: prints to console; extend for email/Slack/webhook."""

from __future__ import annotations

import os
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any

from rich.console import Console

console = Console()


@dataclass
class AlertConfig:
    email_to: str | None = field(default_factory=lambda: os.environ.get("ALERT_EMAIL"))
    smtp_host: str = field(default_factory=lambda: os.environ.get("SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = 587
    smtp_user: str | None = field(default_factory=lambda: os.environ.get("SMTP_USER"))
    smtp_password: str | None = field(default_factory=lambda: os.environ.get("SMTP_PASSWORD"))
    webhook_url: str | None = field(default_factory=lambda: os.environ.get("ALERT_WEBHOOK_URL"))
    thresholds: dict[str, int] = field(
        default_factory=lambda: {
            "economy": int(os.environ.get("ALERT_THRESHOLD_ECONOMY", 30000)),
            "premium-economy": int(os.environ.get("ALERT_THRESHOLD_PREMIUM_ECONOMY", 50000)),
            "business": int(os.environ.get("ALERT_THRESHOLD_BUSINESS", 60000)),
            "first": int(os.environ.get("ALERT_THRESHOLD_FIRST", 80000)),
        }
    )


class Notifier:
    def __init__(self, config: AlertConfig | None = None) -> None:
        self.config = config or AlertConfig()

    def should_alert(self, cabin: str, points: int) -> bool:
        threshold = self.config.thresholds.get(cabin)
        return threshold is not None and points <= threshold

    def send(self, deal: dict[str, Any]) -> None:
        subject = self._subject(deal)
        body = self._body(deal)
        console.print(f"\n[bold yellow]ALERT[/bold yellow] {subject}")
        console.print(body)
        if self.config.email_to and self.config.smtp_user and self.config.smtp_password:
            self._send_email(subject, body)
        elif self.config.webhook_url:
            self._send_webhook(subject, body)

    def _subject(self, deal: dict[str, Any]) -> str:
        return (
            f"Award deal: {deal['origin']} → {deal['destination']} "
            f"({deal['cabin']}) on {deal['flight_date']} — "
            f"{deal['points']:,} pts via {deal.get('source', 'unknown')}"
        )

    def _body(self, deal: dict[str, Any]) -> str:
        return (
            f"Route:       {deal['origin']} → {deal['destination']}\n"
            f"Cabin:       {deal['cabin']}\n"
            f"Date:        {deal['flight_date']}\n"
            f"Program:     {deal.get('source', 'unknown')}\n"
            f"Points:      {deal['points']:,}\n"
            f"Cash fees:   ${deal.get('cash_fees', 0):.0f}\n"
            f"Seats:       {deal.get('seats', '?')}\n"
        )

    def _send_email(self, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.config.smtp_user
        msg["To"] = self.config.email_to
        msg.set_content(body)
        with smtplib.SMTP(self.config.smtp_host, self.config.smtp_port) as s:
            s.starttls()
            s.login(self.config.smtp_user, self.config.smtp_password)
            s.send_message(msg)
        console.print(f"[green]Email sent to {self.config.email_to}[/green]")

    def _send_webhook(self, subject: str, body: str) -> None:
        import httpx
        httpx.post(
            self.config.webhook_url,
            json={"text": f"*{subject}*\n```\n{body}\n```"},
            timeout=10,
        )
        console.print("[green]Webhook notification sent[/green]")
