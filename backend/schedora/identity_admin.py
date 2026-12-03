"""Manage identity through a trusted operator connection to PostgreSQL."""

import argparse
from datetime import timedelta
from getpass import getpass
from uuid import UUID

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from schedora.application.identity import IdentityError, IdentityService, normalized_email, now_utc
from schedora.application.storage import ObjectKey, ObjectStorage
from schedora.application.tenant_access import TenantAccess
from schedora.config import Settings
from schedora.infrastructure.storage import create_storage
from schedora.persistence.database import Database
from schedora.persistence.models.academic import University
from schedora.persistence.models.identity import (
    Account,
    IdentityAudit,
    Invitation,
    LoginSession,
    OIDCIdentity,
    PasswordRecovery,
    TenantFile,
)


def bind_oidc(database: Database, issuer: str, email: str, subject: str) -> None:
    if not subject or len(subject) > 255 or any(ord(char) < 33 for char in subject):
        raise IdentityError(422, "invalid_oidc_subject")
    with database.transaction() as session:
        account = session.scalar(
            select(Account).where(
                Account.email == normalized_email(email),
                Account.active,
                Account.platform_admin.is_(False),
            )
        )
        if account is None:
            raise IdentityError(404, "eligible_account_required")
        session.add(OIDCIdentity(account_id=account.id, issuer=issuer, subject=subject))


def prune_tenant(
    database: Database,
    tenants: TenantAccess,
    storage: ObjectStorage,
    tenant_id: UUID,
) -> None:
    tenants.check_mode(tenant_id)
    now = now_utc()
    with database.tenant_transaction(tenant_id) as session:
        if session.get(University, tenant_id) is None:
            raise IdentityError(404, "university_not_found")
        retention = tenants.privacy(session, tenant_id)
        expired_files = session.scalars(
            select(TenantFile)
            .where(
                TenantFile.tenant_id == tenant_id,
                TenantFile.created_at <= now - timedelta(days=retention.file_retention_days),
            )
            .order_by(TenantFile.created_at)
            .limit(500)
            .with_for_update(skip_locked=True)
        )
        for file in expired_files:
            storage.delete(ObjectKey(tenant_id, file.id))
            session.delete(file)
        session.execute(
            delete(IdentityAudit).where(
                IdentityAudit.tenant_id == tenant_id,
                IdentityAudit.created_at <= now - timedelta(days=retention.audit_retention_days),
            )
        )
        session.execute(
            delete(Invitation).where(
                Invitation.tenant_id == tenant_id,
                Invitation.expires_at <= now,
            )
        )


def prune_credentials(database: Database) -> None:
    now = now_utc()
    with database.transaction() as session:
        session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
        session.execute(delete(PasswordRecovery).where(PasswordRecovery.expires_at <= now))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("bootstrap").add_argument("--email", required=True)
    binding = commands.add_parser("bind-oidc")
    binding.add_argument("--email", required=True)
    binding.add_argument("--subject", required=True)
    commands.add_parser("prune-tenant").add_argument("--tenant", type=UUID, required=True)
    commands.add_parser("prune-credentials")
    args = parser.parse_args()
    settings = Settings()  # type: ignore[call-arg]
    database = Database(settings)
    try:
        if args.command == "bootstrap":
            email = TypeAdapter(EmailStr).validate_python(args.email)
            password = getpass("Initial administrator password: ")
            if password != getpass("Confirm password: "):
                parser.error("passwords differ")
            IdentityService(database, settings).bootstrap(email, password)
        elif args.command == "bind-oidc":
            if not settings.oidc_issuer:
                parser.error("OIDC issuer is not configured")
            email = TypeAdapter(EmailStr).validate_python(args.email)
            bind_oidc(database, settings.oidc_issuer, email, args.subject)
        elif args.command == "prune-tenant":
            tenants = TenantAccess(database, IdentityService(database, settings), settings)
            prune_tenant(database, tenants, create_storage(settings), args.tenant)
        else:
            prune_credentials(database)
    except ValidationError:
        parser.error("invalid email address")
    except IntegrityError:
        parser.error("identity operation conflicts with an existing record")
    except IdentityError as error:
        parser.error(error.code)
    finally:
        database.close()


if __name__ == "__main__":
    main()
