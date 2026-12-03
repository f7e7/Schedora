import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol

import structlog

from schedora.config import Settings

logger = structlog.get_logger(__name__)


class IdentityMailer(Protocol):
    def send(self, recipient: str, action: str, token: str) -> None: ...


class MailDelivery:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, recipient: str, action: str, token: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.smtp_sender or "schedora@localhost"
        message["To"] = recipient
        instructions = {
            "invitation": ("University invitation", "Activate your membership with this code"),
            "reset": ("Password reset", "Reset your password with this code"),
        }
        subject, body = instructions[action]
        message["Subject"] = f"Schedora {subject}"
        message.set_content(
            f"{body}. Keep it private.\n\n{token}\n\n"
            f"Schedora address: {self.settings.auth_origin}/access\n"
            "If you did not expect this message, you may ignore it.\n"
        )
        if self.settings.smtp_host:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=5) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if self.settings.smtp_username and self.settings.smtp_password:
                    smtp.login(
                        self.settings.smtp_username, self.settings.smtp_password.get_secret_value()
                    )
                smtp.send_message(message)
            return
        self.settings.mail_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(
            dir=self.settings.mail_directory,
            prefix="identity-",
            suffix=".tmp",
            delete=False,
        ) as file:
            path = Path(file.name)
            file.write(message.as_bytes())
        path.replace(path.with_suffix(".eml"))


def deliver(mailer: IdentityMailer, recipient: str, action: str, token: str) -> None:
    try:
        mailer.send(recipient, action, token)
    except (OSError, ValueError):
        logger.error("identity.mail_delivery_failed", action=action)
