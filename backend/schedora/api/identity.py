from typing import Annotated, Any, cast

import httpx2
import structlog
from authlib.integrations.base_client import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from joserfc.errors import JoseError
from pydantic import BaseModel, EmailStr, Field, SecretStr
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import RedirectResponse

from schedora.application.identity import (
    IdentityError,
    IdentityService,
    IssuedSession,
    Principal,
    csrf_token,
    normalized_email,
    validate_csrf,
)
from schedora.application.tenant_access import TenantAccess
from schedora.config import Settings
from schedora.infrastructure.identity_delivery import IdentityMailer, deliver
from schedora.infrastructure.identity_limits import IdentityLimiter

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/v1/auth", tags=["identity"])


def settings_for(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def identity_for(request: Request) -> IdentityService:
    return cast(IdentityService, request.app.state.identity)


def tenants_for(request: Request) -> TenantAccess:
    return cast(TenantAccess, request.app.state.tenants)


def limiter_for(request: Request) -> IdentityLimiter:
    return cast(IdentityLimiter, request.app.state.limiter)


def mailer_for(request: Request) -> IdentityMailer:
    return cast(IdentityMailer, request.app.state.mailer)


def source_for(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def cookie_name(settings: Settings) -> str:
    return "__Host-schedora_session" if settings.secure_cookies else "schedora_session"


def token_for(request: Request) -> str | None:
    return request.cookies.get(cookie_name(settings_for(request)))


def require_origin(request: Request) -> None:
    if request.headers.get("origin") != settings_for(request).auth_origin:
        raise IdentityError(403, "origin_rejected")


def authenticated(request: Request) -> Principal:
    token = token_for(request)
    principal = identity_for(request).authenticate(token)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        require_origin(request)
        assert token is not None
        validate_csrf(token, request.headers.get("X-CSRF-Token"))
    return principal


PrincipalDependency = Annotated[Principal, Depends(authenticated)]


class LoginBody(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=1024)
    code: str | None = Field(default=None, min_length=6, max_length=6)


class EmailBody(BaseModel):
    email: EmailStr


class ResetBody(BaseModel):
    token: SecretStr = Field(min_length=20, max_length=100)
    password: SecretStr = Field(min_length=12, max_length=1024)


class ActivationBody(BaseModel):
    token: SecretStr = Field(min_length=20, max_length=100)
    password: SecretStr | None = Field(default=None, min_length=12, max_length=1024)


class PasswordBody(BaseModel):
    password: SecretStr = Field(min_length=1, max_length=1024)


class CodeBody(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


class DisableBody(PasswordBody, CodeBody):
    pass


def set_login_cookie(response: Response, request: Request, issued: IssuedSession) -> None:
    settings = settings_for(request)
    response.set_cookie(
        cookie_name(settings),
        issued.token,
        max_age=issued.seconds,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


@router.get("/options")
def options(request: Request) -> dict[str, bool]:
    settings = settings_for(request)
    return {"oidc": bool(settings.oidc_issuer), "mfa": bool(settings.identity_key)}


@router.post("/login")
def login(request: Request, response: Response, body: LoginBody) -> dict[str, str]:
    require_origin(request)
    limiter = limiter_for(request)
    limiter.enforce("login.source", source_for(request), 40)
    limiter.enforce("login.account", normalized_email(body.email), 8)
    try:
        issued = identity_for(request).login(
            body.email, body.password.get_secret_value(), body.code
        )
    except IdentityError:
        logger.info("identity.login_rejected")
        raise
    logger.info("identity.login_accepted")
    set_login_cookie(response, request, issued)
    return {"csrf_token": csrf_token(issued.token)}


@router.get("/session")
def current_session(request: Request, principal: PrincipalDependency) -> dict[str, object]:
    token = token_for(request)
    assert token is not None
    return {
        "account_id": principal.account_id,
        "platform_admin": principal.platform_admin,
        "tenants": tenants_for(request).own_tenants(principal),
        "csrf_token": csrf_token(token),
    }


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    principal: PrincipalDependency,
    all_sessions: bool = False,
) -> None:
    identity_for(request).sign_out(principal, all_sessions=all_sessions)
    settings = settings_for(request)
    response.delete_cookie(
        cookie_name(settings),
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


@router.post("/invitation/accept")
def activate(request: Request, body: ActivationBody) -> dict[str, object]:
    require_origin(request)
    limiter_for(request).enforce("invitation.source", source_for(request), 20)
    tenant = tenants_for(request).accept(
        body.token.get_secret_value(), body.password.get_secret_value() if body.password else None
    )
    return {"tenant_id": tenant}


@router.post("/password/recovery", status_code=202)
def recovery(request: Request, body: EmailBody, tasks: BackgroundTasks) -> dict[str, str]:
    require_origin(request)
    limiter = limiter_for(request)
    limiter.enforce("reset.source", source_for(request), 15)
    limiter.enforce("reset.account", normalized_email(body.email), 3)
    tasks.add_task(_send_recovery, identity_for(request), mailer_for(request), body.email)
    return {"status": "accepted"}


def _send_recovery(identity: IdentityService, mailer: IdentityMailer, email: str) -> None:
    try:
        delivery = identity.request_reset(email)
    except SQLAlchemyError as error:
        logger.error("identity.recovery_creation_failed", error_type=type(error).__name__)
        return
    if delivery:
        deliver(mailer, delivery.address, "reset", delivery.token)


@router.post("/password/reset", status_code=204)
def reset(request: Request, body: ResetBody) -> None:
    require_origin(request)
    limiter_for(request).enforce("reset.redeem", source_for(request), 15)
    identity_for(request).reset_password(
        body.token.get_secret_value(), body.password.get_secret_value()
    )
    logger.info("identity.password_reset")


@router.post("/mfa/enrollment")
def enroll_mfa(
    request: Request, body: PasswordBody, principal: PrincipalDependency
) -> dict[str, str]:
    limiter_for(request).enforce("mfa.enroll", str(principal.account_id), 5)
    uri = identity_for(request).start_mfa(principal, body.password.get_secret_value())
    return {"provisioning_uri": uri}


@router.post("/mfa/confirm")
def confirm_mfa(
    request: Request,
    response: Response,
    body: CodeBody,
    principal: PrincipalDependency,
) -> dict[str, str]:
    limiter_for(request).enforce("mfa.confirm", str(principal.account_id), 6)
    issued = identity_for(request).confirm_mfa(principal, body.code)
    set_login_cookie(response, request, issued)
    return {"csrf_token": csrf_token(issued.token)}


@router.post("/mfa/disable")
def disable_mfa(
    request: Request,
    response: Response,
    body: DisableBody,
    principal: PrincipalDependency,
) -> dict[str, str]:
    limiter_for(request).enforce("mfa.disable", str(principal.account_id), 6)
    issued = identity_for(request).disable_mfa(
        principal, body.password.get_secret_value(), body.code
    )
    set_login_cookie(response, request, issued)
    return {"csrf_token": csrf_token(issued.token)}


def oidc_client(settings: Settings) -> Any:
    if not settings.oidc_issuer or not settings.oidc_client_secret:
        return None
    oauth = OAuth()
    return oauth.register(
        name="university",
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret.get_secret_value(),
        server_metadata_url=settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid", "code_challenge_method": "S256", "timeout": 5},
    )


@router.get("/oidc/start")
async def oidc_start(request: Request) -> Response:
    client = request.app.state.oidc
    if client is None:
        raise IdentityError(404, "not_found")
    await run_in_threadpool(limiter_for(request).enforce, "oidc.start", source_for(request), 20)
    # The origin check prevents a different site from silently initiating an SSO flow.
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise IdentityError(403, "origin_rejected")
    callback = settings_for(request).auth_origin + "/api/v1/auth/oidc/callback"
    try:
        return cast(Response, await client.authorize_redirect(request, callback))
    except httpx2.HTTPError:
        raise IdentityError(503, "identity_provider_unavailable") from None


@router.get("/oidc/callback")
async def oidc_callback(request: Request) -> Response:
    client = request.app.state.oidc
    if client is None:
        raise IdentityError(404, "not_found")
    await run_in_threadpool(limiter_for(request).enforce, "oidc.callback", source_for(request), 20)
    try:
        token = await client.authorize_access_token(request)
        claims = token.get("userinfo")
        issuer = claims.get("iss") if claims else None
        subject = claims.get("sub") if claims else None
        if not token.get("id_token") or not isinstance(issuer, str) or not isinstance(subject, str):
            raise IdentityError(401, "invalid_oidc_identity")
        issued = await run_in_threadpool(identity_for(request).complete_oidc, issuer, subject)
    except (OAuthError, JoseError):
        logger.info("identity.oidc_rejected")
        raise IdentityError(401, "invalid_oidc_response") from None
    except httpx2.HTTPError:
        raise IdentityError(503, "identity_provider_unavailable") from None
    finally:
        request.session.clear()
    response = RedirectResponse(
        "/access?sso=mfa" if issued.pending_mfa else "/access",
        status_code=303,
    )
    set_login_cookie(response, request, issued)
    return response


@router.post("/oidc/mfa")
def oidc_mfa(request: Request, response: Response, body: CodeBody) -> dict[str, str]:
    require_origin(request)
    limiter_for(request).enforce("oidc.mfa", source_for(request), 8)
    issued = identity_for(request).verify_oidc_mfa(token_for(request), body.code)
    set_login_cookie(response, request, issued)
    return {"csrf_token": csrf_token(issued.token)}
