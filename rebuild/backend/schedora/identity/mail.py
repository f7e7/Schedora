import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from schedora.config import Settings
from schedora.metrics import STORAGE


class Mailer(Protocol):
    def send(self, recipient: str, purpose: str, code: str) -> None: ...


class ConfiguredMailer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, recipient: str, purpose: str, code: str) -> None:
        try:
            self._send(recipient, purpose, code)
        except (OSError, smtplib.SMTPException):
            STORAGE.labels("smtp" if self.settings.smtp_host else "mail_spool").inc()
            raise

    def _send(self, recipient: str, purpose: str, code: str) -> None:
        settings = self.settings
        message = EmailMessage()
        message["From"] = settings.smtp_sender or "schedora@localhost"
        message["To"] = recipient
        message["Subject"] = "Schedora account code"
        message.set_content(f"{purpose}\n{code}\n")
        if settings.smtp_host:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=8) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if settings.smtp_user and settings.smtp_password:
                    smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
                smtp.send_message(message)
        elif settings.mail_directory:
            self._spool(settings.mail_directory, message)
        else:
            raise RuntimeError("Identity mail delivery is not configured")

    @staticmethod
    def _spool(directory: Path, message: EmailMessage) -> None:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = directory / f"{uuid4().hex}.eml"
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
            file.write(message.as_bytes())
