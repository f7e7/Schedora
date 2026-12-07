import hashlib
import hmac
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from schedora.config import Settings
from schedora.database import Database
from schedora.identity.mail import Mailer
from schedora.identity.models import Account, AuthLimit, LoginSession, PasswordRecovery

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)
TOKEN_TTL = timedelta(minutes=30)
LOGGER = logging.getLogger("schedora.identity")


class IdentityError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_for(token: str) -> str:
    return digest(f"schedora.csrf:{token}")


def normalize_email(value: str) -> str:
    email = value.strip().casefold()
    if len(email) > 254 or not re.fullmatch(
        r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,}", email
    ):
        raise IdentityError(422, "invalid_email")
    return email


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 256:
        raise IdentityError(422, "invalid_password_length")
    return PASSWORDS.hash(password)


def verified(password_hash: str, password: str) -> bool:
    if len(password) > 256:
        return False
    try:
        return PASSWORDS.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


@dataclass(frozen=True)
class Principal:
    account_id: UUID
    platform_admin: bool
    token_hash: str
    csrf_hash: str


@dataclass(frozen=True)
class Credentials:
    token: str
    csrf: str


class Auth:
    def __init__(self, database: Database, settings: Settings, mailer: Mailer) -> None:
        self.db = database
        self.settings = settings
        self.mailer = mailer
        self.dummy_hash = PASSWORDS.hash(secrets.token_urlsafe(32))
        self.cipher = (
            Fernet(settings.mfa_key.get_secret_value().encode()) if settings.mfa_key else None
        )

    def rate_limit(self, subject: str, limit: int, duration: int) -> None:
        key = digest(subject)
        window = int(datetime.now(UTC).timestamp()) // duration
        with self.db.sessions.begin() as session:
            session.execute(
                delete(AuthLimit).where(AuthLimit.key == key, AuthLimit.window < window)
            )
            statement = insert(AuthLimit).values(key=key, window=window, attempts=1)
            attempts = session.scalar(
                statement.on_conflict_do_update(
                    index_elements=[AuthLimit.key, AuthLimit.window],
                    set_={"attempts": AuthLimit.attempts + 1},
                    where=AuthLimit.attempts < limit,
                ).returning(AuthLimit.attempts)
            )
        if attempts is None:
            raise IdentityError(429, "rate_limited")

    def login(self, email: str, password: str, code: str | None, client: str) -> Credentials:
        email = normalize_email(email)
        self.rate_limit(f"login:ip:{client}", 60, 300)
        self.rate_limit(f"login:email:{email}", 12, 300)
        with self.db.sessions.begin() as session:
            account = session.scalar(
                select(Account).where(Account.email == email).with_for_update()
            )
            valid = verified(account.password_hash if account else self.dummy_hash, password)
            if not valid or account is None or account.disabled_at is not None:
                raise IdentityError(401, "invalid_credentials")
            if account.mfa_secret is not None:
                self._validate_mfa(account, code, account.mfa_secret)
            if PASSWORDS.check_needs_rehash(account.password_hash):
                account.password_hash = PASSWORDS.hash(password)
            now = datetime.now(UTC)
            token = secrets.token_urlsafe(32)
            csrf = csrf_for(token)
            expiry = now + timedelta(seconds=self.settings.session_lifetime_seconds)
            session.add(
                LoginSession(
                    token_hash=digest(token),
                    account_id=account.id,
                    csrf_hash=digest(csrf),
                    expires_at=expiry,
                    idle_until=min(
                        expiry,
                        now + timedelta(seconds=self.settings.session_idle_seconds),
                    ),
                )
            )
            return Credentials(token, csrf)

    def principal(self, token: str | None) -> Principal:
        if not token or len(token) != 43:
            raise IdentityError(401, "authentication_required")
        key = digest(token)
        with self.db.sessions.begin() as session:
            record = session.get(LoginSession, key, with_for_update=True)
            now = datetime.now(UTC)
            if (
                record is None
                or record.revoked_at
                or min(record.idle_until, record.expires_at) <= now
            ):
                raise IdentityError(401, "authentication_required")
            account = session.get(Account, record.account_id)
            if account is None or account.disabled_at:
                raise IdentityError(401, "authentication_required")
            record.idle_until = min(
                record.expires_at,
                now + timedelta(seconds=self.settings.session_idle_seconds),
            )
            return Principal(account.id, account.platform_admin, key, record.csrf_hash)

    def logout(self, principal: Principal) -> None:
        with self.db.sessions.begin() as session:
            session.execute(
                update(LoginSession)
                .where(
                    LoginSession.token_hash == principal.token_hash,
                )
                .values(revoked_at=datetime.now(UTC))
            )

    def request_reset(self, email: str, client: str) -> tuple[str, str] | None:
        email = normalize_email(email)
        self.rate_limit(f"reset:ip:{client}", 40, 900)
        self.rate_limit(f"reset:email:{email}", 4, 900)
        token = secrets.token_urlsafe(32)
        with self.db.sessions.begin() as session:
            account = session.scalar(
                select(Account).where(Account.email == email).with_for_update()
            )
            if account is None or account.disabled_at is not None:
                return None
            now = datetime.now(UTC)
            session.execute(
                update(PasswordRecovery)
                .where(
                    PasswordRecovery.account_id == account.id,
                    PasswordRecovery.used_at.is_(None),
                )
                .values(used_at=now)
            )
            session.add(
                PasswordRecovery(
                    token_hash=digest(token),
                    account_id=account.id,
                    expires_at=now + TOKEN_TTL,
                )
            )
        return email, token

    def send_reset(self, email: str, token: str) -> None:
        try:
            self.mailer.send(email, "password reset", token)
        except (OSError, RuntimeError):
            LOGGER.warning("identity_recovery_delivery_failed")

    def reset(self, code: str, password: str, client: str) -> None:
        self.rate_limit(f"consume-reset:ip:{client}", 30, 300)
        key = digest(code)
        with self.db.sessions.begin() as session:
            recovery = session.get(PasswordRecovery, key)
            if recovery is None:
                raise IdentityError(400, "invalid_code")
            account = session.get(Account, recovery.account_id, with_for_update=True)
            session.refresh(recovery)
            now = datetime.now(UTC)
            if not account or account.disabled_at or recovery.used_at or recovery.expires_at <= now:
                raise IdentityError(400, "invalid_code")
            recovery.used_at = now
            account.password_hash = hash_password(password)
            account.mfa_pending = None
            account.mfa_pending_until = None
            self._revoke_all(session, account.id, now)

    def enroll_mfa(self, principal: Principal, password: str) -> str:
        cipher = self._cipher()
        with self.db.sessions.begin() as session:
            account = self._current_account(session, principal, password)
            if account.mfa_secret:
                raise IdentityError(409, "mfa_already_enabled")
            secret = pyotp.random_base32()
            account.mfa_pending = cipher.encrypt(secret.encode())
            account.mfa_pending_until = datetime.now(UTC) + timedelta(minutes=10)
            return pyotp.TOTP(secret).provisioning_uri(account.email, issuer_name="Schedora")

    def change_mfa(self, principal: Principal, password: str, code: str, enable: bool) -> None:
        with self.db.sessions.begin() as session:
            account = self._current_account(session, principal, password)
            now = datetime.now(UTC)
            secret = account.mfa_pending if enable else account.mfa_secret
            if secret is None or (
                enable and (account.mfa_pending_until is None or account.mfa_pending_until <= now)
            ):
                raise IdentityError(409, "mfa_setup_required")
            self._validate_mfa(account, code, secret)
            account.mfa_secret = secret if enable else None
            if not enable:
                account.mfa_step = None
            account.mfa_pending = None
            account.mfa_pending_until = None
            self._revoke_all(session, account.id, now)

    @staticmethod
    def _current_account(session: Session, principal: Principal, password: str) -> Account:
        account = session.get(Account, principal.account_id, with_for_update=True)
        if not account or account.disabled_at or not verified(account.password_hash, password):
            raise IdentityError(401, "invalid_credentials")
        return account

    @staticmethod
    def _revoke_all(session: Session, account_id: UUID, now: datetime) -> None:
        session.execute(
            update(LoginSession)
            .where(
                LoginSession.account_id == account_id,
                LoginSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    def _cipher(self) -> Fernet:
        if self.cipher is None:
            raise IdentityError(409, "mfa_unavailable")
        return self.cipher

    def _validate_mfa(self, account: Account, code: str | None, encrypted: bytes) -> None:
        if code is None or not re.fullmatch(r"[0-9]{6}", code):
            raise IdentityError(401, "mfa_code_required")
        totp = pyotp.TOTP(self._cipher().decrypt(encrypted).decode())
        now = int(datetime.now(UTC).timestamp())
        step = now // totp.interval
        for candidate in (step - 1, step, step + 1):
            if account.mfa_step is not None and candidate <= account.mfa_step:
                continue
            if hmac.compare_digest(totp.at(candidate * totp.interval), code):
                account.mfa_step = candidate
                return
        raise IdentityError(401, "invalid_mfa_code")
