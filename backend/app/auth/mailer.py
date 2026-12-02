"""Outbound email. Swap the implementation without touching auth logic."""
import asyncio
import smtplib
import ssl
from abc import ABC, abstractmethod
from email.message import EmailMessage

from app.core.config import get_settings


class Mailer(ABC):
    @abstractmethod
    async def send(self, to: str, subject: str, body: str) -> None: ...


class ConsoleMailer(Mailer):
    """Development only: prints to stdout (deliberately NOT the structured logger, which redacts tokens)."""

    async def send(self, to: str, subject: str, body: str) -> None:
        if not get_settings().is_production:
            print(f"\n--- email to {to} ---\n{subject}\n{body}\n---------------------\n", flush=True)


class SMTPMailer(Mailer):
    async def send(self, to: str, subject: str, body: str) -> None:
        s = get_settings()
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
        msg.set_content(body)

        def _send() -> None:
            context = ssl.create_default_context()  # checks the server's certificate and name
            if s.smtp_security == "ssl":
                server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15, context=context)
            else:
                server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15)
            with server as smtp:
                if s.smtp_security == "starttls":
                    smtp.starttls(context=context)
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(msg)

        await asyncio.to_thread(_send)


def get_mailer() -> Mailer:
    return SMTPMailer() if get_settings().smtp_host else ConsoleMailer()
