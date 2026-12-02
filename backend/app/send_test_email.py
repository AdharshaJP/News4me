"""`python -m app.send_test_email you@example.org` sends one message with the configured SMTP settings."""
import asyncio
import sys

from app.auth.mailer import get_mailer
from app.core.config import get_settings


async def run(to: str) -> None:
    if not get_settings().smtp_host:
        raise SystemExit("SMTP_HOST is empty. Set the SMTP_* settings first.")
    try:
        await get_mailer().send(to, "News4me test email", "If you can read this, News4me can send email.\n")
    except Exception as exc:  # noqa: BLE001 - show the operator what the mail server said
        raise SystemExit(f"Sending failed: {type(exc).__name__}: {exc}")
    print(f"Sent to {to}. Check the inbox and the spam folder.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m app.send_test_email you@example.org")
    asyncio.run(run(sys.argv[1]))
