from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from uuid import UUID

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from schedora.config import Settings
from schedora.persistence.database import Database
from schedora.persistence.models.identity import (
    Account,
    LoginSession,
    OIDCIdentity,
    PasswordRecovery,
)


class IdentityError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


def now_utc() -> datetime:
    return datetime.now(UTC)


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def csrf_token(token: str) -> str:
    return digest(f"schedora.csrf.{token}")


def validate_csrf(token: str, supplied: str | None) -> None:
    if supplied is None or not compare_digest(csrf_token(token).encode(), supplied.encode()):
        raise IdentityError(403, "csrf_rejected")


def new_token() -> str:
    return token_urlsafe(32)


def normalized_email(email: str) -> str:
    return email.strip().lower()


@dataclass(frozen=True)
class Principal:
    account_id: UUID
    platform_admin: bool
    session_id: UUID


@dataclass(frozen=True)
class IssuedSession:
    token: str
    seconds: int
    pending_mfa: bool = False


@dataclass(frozen=True)
class RecoveryDelivery:
    address: str
    token: str


class IdentityService:
    def __init__(self, database: Database, settings: Settings) -> None:
        self.db = database
        self.settings = settings
        self.passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)
        self.dummy_hash = self.passwords.hash(new_token())
        self.fernet = (
            Fernet(settings.identity_key.get_secret_value().encode())
            if settings.identity_key
            else None
        )

    def hash_new_password(self, password: str) -> str:
        if not 12 <= len(password) <= 1024:
            raise IdentityError(422, "password_length")
        return self.passwords.hash(password)

    def verify_password(self, account: Account | None, password: str) -> bool:
        stored = account.password_hash if account else None
        try:
            self.passwords.verify(stored or self.dummy_hash, password)
        except (InvalidHashError, VerificationError):
            return False
        return bool(stored and account and account.active)

    @staticmethod
    def lock_email(session: Session, email: str) -> None:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 41))"),
            {"email": email},
        )

    def bootstrap(self, email: str, password: str) -> UUID:
        email = normalized_email(email)
        password_hash = self.hash_new_password(password)
        with self.db.transaction() as session:
            session.execute(text("SELECT pg_advisory_xact_lock(17962204)"))
            if (
                session.scalar(select(Account.id).where(Account.platform_admin).limit(1))
                is not None
            ):
                raise IdentityError(409, "platform_admin_already_bootstrapped")
            self.lock_email(session, email)
            if session.scalar(select(Account.id).where(Account.email == email)) is not None:
                raise IdentityError(409, "email_in_use")
            account = Account(email=email, password_hash=password_hash, platform_admin=True)
            session.add(account)
            session.flush()
            return account.id

    def login(self, email: str, password: str, code: str | None) -> IssuedSession:
        email = normalized_email(email)
        with self.db.transaction() as session:
            account = session.scalar(select(Account).where(Account.email == email))
            if not self.verify_password(account, password) or account is None:
                raise IdentityError(401, "invalid_credentials")
            # Serialize issuance against resets, factor changes and account disablement.
            old_hash = account.password_hash
            session.refresh(account, with_for_update=True)
            if not account.active or account.password_hash != old_hash:
                raise IdentityError(401, "invalid_credentials")
            self._check_mfa(account, code)
            if account.password_hash and self.passwords.check_needs_rehash(account.password_hash):
                account.password_hash = self.passwords.hash(password)
            return self._issue(session, account.id)

    def authenticate(self, token: str | None) -> Principal:
        with self.db.transaction() as session:
            row, account = self._active_session(session, token)
            now = now_utc()
            if now - row.last_seen_at >= timedelta(seconds=30):
                session.execute(
                    update(LoginSession)
                    .where(
                        LoginSession.id == row.id,
                        LoginSession.revoked_at.is_(None),
                        LoginSession.last_seen_at < now,
                    )
                    .values(last_seen_at=now)
                )
            return Principal(account.id, account.platform_admin, row.id)

    def sign_out(self, principal: Principal, *, all_sessions: bool = False) -> None:
        with self.db.transaction() as session:
            if all_sessions:
                session.execute(
                    select(Account.id)
                    .where(
                        Account.id == principal.account_id,
                    )
                    .with_for_update()
                )
                self._revoke_all(session, principal.account_id)
            else:
                session.execute(
                    update(LoginSession)
                    .where(
                        LoginSession.id == principal.session_id,
                        LoginSession.account_id == principal.account_id,
                        LoginSession.revoked_at.is_(None),
                    )
                    .values(revoked_at=now_utc())
                )

    def request_reset(self, email: str) -> RecoveryDelivery | None:
        with self.db.transaction() as session:
            account = session.scalar(
                select(Account)
                .where(
                    Account.email == normalized_email(email),
                    Account.active,
                    Account.password_hash.is_not(None),
                )
                .with_for_update()
            )
            if account is None:
                return None
            now = now_utc()
            session.execute(
                update(PasswordRecovery)
                .where(
                    PasswordRecovery.account_id == account.id,
                    PasswordRecovery.used_at.is_(None),
                )
                .values(used_at=now)
            )
            token = new_token()
            session.add(
                PasswordRecovery(
                    account_id=account.id,
                    token_digest=digest(token),
                    expires_at=now + timedelta(seconds=self.settings.reset_lifetime_seconds),
                )
            )
            return RecoveryDelivery(account.email, token)

    def reset_password(self, token: str, password: str) -> None:
        with self.db.transaction() as session:
            pending = session.scalar(
                select(PasswordRecovery).where(
                    PasswordRecovery.token_digest == digest(token),
                    PasswordRecovery.used_at.is_(None),
                    PasswordRecovery.expires_at > now_utc(),
                )
            )
            if pending is None:
                raise IdentityError(400, "invalid_or_expired_token")
            account = session.get(Account, pending.account_id, with_for_update=True)
            session.refresh(pending, with_for_update=True)
            if (
                account is None
                or not account.active
                or pending.used_at is not None
                or pending.expires_at <= now_utc()
            ):
                raise IdentityError(400, "invalid_or_expired_token")
            account.password_hash = self.hash_new_password(password)
            account.pending_mfa_secret = None
            account.pending_mfa_expires_at = None
            session.execute(
                update(PasswordRecovery)
                .where(
                    PasswordRecovery.account_id == account.id,
                    PasswordRecovery.used_at.is_(None),
                )
                .values(used_at=now_utc())
            )
            self._revoke_all(session, account.id)

    def start_mfa(self, principal: Principal, password: str) -> str:
        fernet = self._mfa_cipher()
        with self.db.transaction() as session:
            account = self._confirm_password(session, principal, password)
            if account.mfa_secret:
                raise IdentityError(409, "mfa_already_enabled")
            secret = pyotp.random_base32()
            account.pending_mfa_secret = fernet.encrypt(secret.encode()).decode()
            account.pending_mfa_expires_at = now_utc() + timedelta(minutes=10)
            return pyotp.TOTP(secret).provisioning_uri(account.email, issuer_name="Schedora")

    def confirm_mfa(self, principal: Principal, code: str) -> IssuedSession:
        with self.db.transaction() as session:
            account = self._locked_account(session, principal)
            if (
                account.mfa_secret
                or not account.pending_mfa_secret
                or not account.pending_mfa_expires_at
                or account.pending_mfa_expires_at <= now_utc()
            ):
                raise IdentityError(400, "mfa_enrollment_unavailable")
            counter = self._totp_counter(account.pending_mfa_secret, code)
            account.mfa_secret = account.pending_mfa_secret
            account.mfa_last_counter = counter
            account.pending_mfa_secret = None
            account.pending_mfa_expires_at = None
            self._revoke_all(session, account.id)
            return self._issue(session, account.id)

    def disable_mfa(self, principal: Principal, password: str, code: str) -> IssuedSession:
        with self.db.transaction() as session:
            account = self._confirm_password(session, principal, password)
            if not account.mfa_secret:
                raise IdentityError(409, "mfa_not_enabled")
            self._check_mfa(account, code)
            account.mfa_secret = None
            account.mfa_last_counter = None
            self._revoke_all(session, account.id)
            return self._issue(session, account.id)

    def complete_oidc(self, issuer: str, subject: str) -> IssuedSession:
        if self.settings.oidc_issuer != issuer or not subject:
            raise IdentityError(401, "invalid_oidc_identity")
        with self.db.transaction() as session:
            account = session.scalar(
                select(Account)
                .join(
                    OIDCIdentity,
                    Account.id == OIDCIdentity.account_id,
                )
                .where(
                    OIDCIdentity.issuer == issuer,
                    OIDCIdentity.subject == subject,
                    Account.active,
                    Account.platform_admin.is_(False),
                )
                .with_for_update(of=Account)
            )
            if account is None:
                raise IdentityError(401, "invalid_oidc_identity")
            return self._issue(session, account.id, pending=bool(account.mfa_secret))

    def verify_oidc_mfa(self, token: str | None, code: str) -> IssuedSession:
        with self.db.transaction() as session:
            row, account = self._active_session(session, token, pending=True)
            session.refresh(account, with_for_update=True)
            session.refresh(row, with_for_update=True)
            now = now_utc()
            if (
                not account.active
                or not account.mfa_secret
                or row.revoked_at is not None
                or row.expires_at <= now
                or not row.oidc_pending
                or row.last_seen_at <= now - timedelta(seconds=self.settings.session_idle_seconds)
            ):
                raise IdentityError(401, "session_required")
            self._check_mfa(account, code)
            row.revoked_at = now_utc()
            return self._issue(session, account.id)

    def _active_session(
        self,
        session: Session,
        token: str | None,
        *,
        pending: bool = False,
    ) -> tuple[LoginSession, Account]:
        if not token or len(token) != 43:
            raise IdentityError(401, "session_required")
        now = now_utc()
        result = session.execute(
            select(LoginSession, Account)
            .join(
                Account,
                Account.id == LoginSession.account_id,
            )
            .where(
                LoginSession.token_digest == digest(token),
                LoginSession.expires_at > now,
                LoginSession.last_seen_at
                > now - timedelta(seconds=self.settings.session_idle_seconds),
                LoginSession.revoked_at.is_(None),
                LoginSession.oidc_pending == pending,
                Account.active,
            )
        ).one_or_none()
        if result is None:
            raise IdentityError(401, "session_required")
        row, account = result
        return row, account

    def _locked_account(self, session: Session, principal: Principal) -> Account:
        now = now_utc()
        account = session.get(Account, principal.account_id, with_for_update=True)
        active_session = session.scalar(
            select(LoginSession.id).where(
                LoginSession.id == principal.session_id,
                LoginSession.account_id == principal.account_id,
                LoginSession.revoked_at.is_(None),
                LoginSession.expires_at > now,
                LoginSession.last_seen_at
                > now - timedelta(seconds=self.settings.session_idle_seconds),
                LoginSession.oidc_pending.is_(False),
            )
        )
        if account is None or not account.active or active_session is None:
            raise IdentityError(401, "session_required")
        return account

    def _confirm_password(self, session: Session, principal: Principal, password: str) -> Account:
        account = self._locked_account(session, principal)
        if not self.verify_password(account, password):
            raise IdentityError(401, "invalid_credentials")
        return account

    def _mfa_cipher(self) -> Fernet:
        if self.fernet is None:
            raise IdentityError(503, "mfa_unconfigured")
        return self.fernet

    def _totp_counter(self, encrypted: str, code: str) -> int:
        if len(code) != 6 or not code.isascii() or not code.isdecimal():
            raise IdentityError(401, "invalid_mfa_code")
        secret = self._mfa_cipher().decrypt(encrypted.encode()).decode()
        totp = pyotp.TOTP(secret)
        current = int(now_utc().timestamp()) // totp.interval
        for counter in (current, current - 1, current + 1):
            if compare_digest(totp.generate_otp(counter), code):
                return counter
        raise IdentityError(401, "invalid_mfa_code")

    def _check_mfa(self, account: Account, code: str | None) -> None:
        if account.mfa_secret is None:
            return
        if code is None:
            raise IdentityError(401, "mfa_required")
        counter = self._totp_counter(account.mfa_secret, code)
        if account.mfa_last_counter is not None and counter <= account.mfa_last_counter:
            raise IdentityError(401, "invalid_mfa_code")
        account.mfa_last_counter = counter

    def _issue(self, session: Session, account_id: UUID, *, pending: bool = False) -> IssuedSession:
        now = now_utc()
        seconds = (
            min(300, self.settings.session_lifetime_seconds)
            if pending
            else (self.settings.session_lifetime_seconds)
        )
        token = new_token()
        session.add(
            LoginSession(
                account_id=account_id,
                token_digest=digest(token),
                oidc_pending=pending,
                expires_at=now + timedelta(seconds=seconds),
                last_seen_at=now,
            )
        )
        return IssuedSession(token, seconds, pending)

    @staticmethod
    def _revoke_all(session: Session, account_id: UUID) -> None:
        session.execute(
            update(LoginSession)
            .where(
                LoginSession.account_id == account_id,
                LoginSession.revoked_at.is_(None),
            )
            .values(revoked_at=now_utc())
        )
