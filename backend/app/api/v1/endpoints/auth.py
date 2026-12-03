from datetime import datetime, timedelta, timezone
import secrets
from typing import Optional
from uuid import UUID
from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload


from app.api.deps import get_current_active_user
from app.core.config import settings
from app.core.errors import CodedHTTPException
from app.core.database import get_db, get_session_factory
from app.core.security import (
    JWTError,
    clear_auth_cookies,
    decode_token,
    hash_password,
    set_auth_cookies,
    verify_password,
    verify_csrf_token,
)
from app.models.user import Role, User
from app.schemas.auth import (
    MessageResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    UserLoginRequest,
    UserRegisterRequest,
    ChangePasswordRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    UserResponse,
    VerifyEmailRequest,
    CodeSentResponse,
    EmailCodeRequest,
    EmailOnlyRequest,
    PasswordResetWithCode,
    PhoneCodeRequest,
)
from app.core.phone import mask_phone, normalize_pk_mobile
from app.services import (
    auth_service,
    email_service,
    rate_limit_service,
    session_service,
    sms_service,
    supabase_auth_service,
    verification_service,
)

router = APIRouter()


def _require_local_auth() -> None:
    if settings.AUTH_PROVIDER == "supabase":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Use Supabase Auth for this operation.",
        )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register New User Account",
)
async def register(
    schema: UserRegisterRequest,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    session_factory=Depends(get_session_factory),
):
    """Register a new buyer or seller account and send the e-mail verification link."""
    _require_local_auth()
    await rate_limit_service.hit(
        db,
        "register_ip",
        rate_limit_service.client_ip(request),
        limit=settings.RATE_LIMIT_REGISTER_PER_IP,
        window_seconds=settings.RATE_LIMIT_REGISTER_WINDOW_SECONDS,
    )
    user = await auth_service.register_user(db, schema)
    await _queue_verification(db, user)
    await db.commit()
    background.add_task(email_service.deliver_in_background, session_factory)
    return user


@router.post(
    "/supabase/session",
    response_model=UserResponse,
    summary="Exchange a confirmed Supabase session for a PakFind session",
)
async def create_supabase_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Verify a Supabase identity, link its local profile, and issue PakFind cookies."""
    authorization = request.headers.get("authorization", "")
    scheme, _, access_token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not access_token.strip():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="A Supabase access token is required.")
    await rate_limit_service.hit(
        db,
        "login_ip",
        rate_limit_service.client_ip(request),
        limit=settings.RATE_LIMIT_LOGIN_PER_IP,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
    )
    identity = await supabase_auth_service.verify_access_token(access_token.strip())

    user_query = (
        select(User)
        .options(selectinload(User.roles))
        .where(User.auth_user_id == identity.id)
    )
    result = await db.execute(user_query)
    user = result.scalar_one_or_none()

    if user is None:
        user = await auth_service.get_user_by_email(db, identity.email)

    if user is not None:
        if user.auth_user_id is not None and user.auth_user_id != identity.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This account is linked to another sign-in.")
        if user.email != identity.email:
            email_owner = await auth_service.get_user_by_email(db, identity.email)
            if email_owner is not None and email_owner.id != user.id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This e-mail address is already in use.")
            user.email = identity.email
        user.auth_user_id = identity.id
        user.is_email_verified = True
    else:
        metadata = identity.user_metadata
        full_name = metadata.get("full_name")
        if not isinstance(full_name, str) or not 2 <= len(full_name.strip()) <= 100:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The Supabase profile is missing a valid full name.",
            )
        role_name = metadata.get("role_name", "buyer")
        if not isinstance(role_name, str) or role_name not in {"buyer", "seller"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The requested account role is not allowed.",
            )
        phone_number = metadata.get("phone_number")
        if phone_number is not None:
            if not isinstance(phone_number, str):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The Supabase profile contains an invalid mobile number.",
                )
            try:
                phone_number = normalize_pk_mobile(phone_number) if phone_number else None
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The Supabase profile contains an invalid mobile number.",
                ) from exc

        role_result = await db.execute(select(Role).where(Role.name == role_name))
        role = role_result.scalar_one_or_none()
        if role is None:
            role = Role(name=role_name, description=f"{role_name.capitalize()} account")
            db.add(role)
            await db.flush()

        user = User(
            email=identity.email,
            auth_user_id=identity.id,
            hashed_password=hash_password(secrets.token_urlsafe(48)),
            full_name=full_name.strip(),
            phone_number=phone_number,
            account_status="active",
            is_email_verified=True,
        )
        user.roles.append(role)
        db.add(user)
        await db.flush()

    if user.account_status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account is suspended. Contact PakFind support.")

    issued = await session_service.issue_session(db, user)
    await db.commit()
    set_auth_cookies(
        response=response,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )
    return user


@router.post(
    "/supabase/password-changed",
    response_model=MessageResponse,
    summary="Revoke PakFind sessions after a Supabase password change",
)
async def supabase_password_changed(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    if not settings.supabase_auth_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    await session_service.revoke_all_user_sessions(db, current_user, reason="password_change")
    await db.commit()
    return MessageResponse(message="PakFind sessions revoked.")


async def _queue_verification(db: AsyncSession, user: User) -> None:
    """Queue a 6-digit e-mail verification code (Batch 9; replaces the e-mailed link)."""
    code = await verification_service.issue(db, user, "email_verify", user.email)
    subject, body, html_body = email_service.verification_code_email(user.full_name, code)
    email_service.queue(db, to=user.email, subject=subject, body=body, html_body=html_body, purpose="email_verification")


def _email_delivery_word() -> str:
    if settings.email_delivery_enabled:
        return "queued"
    return "logged" if settings.EMAIL_BACKEND == "console" else "not_sent"


@router.post(
    "/resend-verification",
    response_model=MessageResponse,
    summary="Send the e-mail verification code again (signed in)",
)
async def resend_verification(
    background: BackgroundTasks,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    session_factory=Depends(get_session_factory),
):
    _require_local_auth()
    if current_user.is_email_verified:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="E-mail address is already verified")
    await rate_limit_service.hit(
        db, "verify_resend", str(current_user.id), limit=3, window_seconds=settings.RATE_LIMIT_RESET_WINDOW_SECONDS
    )
    await _queue_verification(db, current_user)
    await db.commit()
    background.add_task(email_service.deliver_in_background, session_factory)
    return MessageResponse(message=_email_notice("A new verification code"))


def _email_notice(what: str) -> str:
    if settings.email_delivery_enabled:
        return f"{what} has been queued for delivery to your e-mail address."
    return f"{what} was created, but e-mail delivery is not enabled on this server yet; please contact support."


@router.post(
    "/login",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate User & Issue Session Cookies",
)
async def login(
    schema: UserLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Verify user credentials and set secure HTTP-Only auth cookies.

    Rate limited per client address (all attempts) and per account (failed
    attempts only), audit H-11.
    """
    _require_local_auth()
    await rate_limit_service.hit(
        db,
        "login_ip",
        rate_limit_service.client_ip(request),
        limit=settings.RATE_LIMIT_LOGIN_PER_IP,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
    )
    failure_limit = dict(
        limit=settings.RATE_LIMIT_LOGIN_FAILURES_PER_ACCOUNT,
        window_seconds=settings.RATE_LIMIT_LOGIN_FAILURE_WINDOW_SECONDS,
        hashed=True,
    )
    await rate_limit_service.check(db, "login_fail", schema.email, **failure_limit)
    user = await auth_service.authenticate_user(db, schema.email, schema.password)
    if not user:
        await rate_limit_service.hit(db, "login_fail", schema.email, **failure_limit)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    issued = await session_service.issue_session(db, user)
    await db.commit()
    set_auth_cookies(
        response=response,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )

    return user


@router.post(
    "/refresh",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate Refresh Token and Issue New Session Cookies",
)
async def refresh(
    request: Request,
    response: Response,
    body: Optional[RefreshRequest] = Body(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Exchange a refresh token (cookie or JSON body) for a new access/refresh pair.

    Each refresh token works once. Presenting a spent token ends every session
    of the account. Cookie-based refresh requires the CSRF header.
    """
    await rate_limit_service.hit(
        db,
        "refresh_ip",
        rate_limit_service.client_ip(request),
        limit=settings.RATE_LIMIT_REFRESH_PER_IP,
        window_seconds=settings.RATE_LIMIT_REFRESH_WINDOW_SECONDS,
    )
    token = body.refresh_token if body and body.refresh_token else None
    if token is None:
        token = request.cookies.get("refresh_token")
        csrf_cookie = request.cookies.get("csrf_token")
        csrf_header = request.headers.get("x-csrf-token")
        if token and not (csrf_cookie and csrf_header and verify_csrf_token(csrf_header, csrf_cookie)):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token missing or invalid")
    invalid = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")
    if not token:
        raise invalid
    try:
        payload = decode_token(token)
    except JWTError:
        raise invalid
    if payload.type != "refresh" or not payload.sub or not payload.jti:
        raise invalid
    try:
        user = await auth_service.get_user_by_id(db, UUID(payload.sub))
    except ValueError:
        raise invalid
    if not user or user.account_status != "active":
        raise invalid
    try:
        issued = await session_service.rotate_refresh_token(db, jti=payload.jti, user=user, token_sv=payload.sv)
    except session_service.RefreshRejected:
        clear_auth_cookies(response)
        raise invalid
    await db.commit()
    set_auth_cookies(
        response=response,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )
    return user


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Current Authenticated User",
)
async def get_me(
    current_user: User = Depends(get_current_active_user),
):
    """Retrieve profile and roles for current authenticated and active user."""
    return current_user


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Terminate User Session",
)
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Revoke active session token JTI and clear client authentication and CSRF cookies."""
    token: Optional[str] = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        elif auth_header:
            token = auth_header.strip()

    # Revoke both the access token and the refresh token presented with this
    # logout, so neither can be replayed afterwards (audit C-7). Revocation is
    # stored in PostgreSQL (audit M-1).
    for candidate in (token, request.cookies.get("refresh_token")):
        if not candidate:
            continue
        try:
            payload = decode_token(candidate)
        except JWTError:
            continue
        if not payload.jti:
            continue
        if payload.type == "refresh":
            await session_service.revoke_refresh_token(db, payload.jti, reason="logout")
            continue
        exp_dt = (
            datetime.fromtimestamp(payload.exp, tz=timezone.utc)
            if payload.exp
            else datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
        )
        user_id = None
        try:
            user_id = UUID(payload.sub) if payload.sub else None
        except ValueError:
            pass
        await session_service.revoke_token(
            db, payload.jti, expires_at=exp_dt, user_id=user_id, token_type=payload.type or "access", reason="logout"
        )
    await db.commit()

    clear_auth_cookies(response)
    return MessageResponse(message="Successfully logged out")


@router.post(
    "/verify-email",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify User Email Address",
)
async def verify_email(
    payload: Optional[VerifyEmailRequest] = None,
    token: Optional[str] = Query(None, description="Optional email token query param"),
    db: AsyncSession = Depends(get_db),
):
    """Validate verification token and activate user email verified status."""
    _require_local_auth()
    token_str = (payload.token if payload else None) or token
    if not token_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token is required",
        )

    user_id = auth_service.verify_email_token(token_str)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token",
        )

    user = await auth_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found",
        )

    user.is_email_verified = True
    await db.commit()

    return MessageResponse(message="Email successfully verified")


@router.post(
    "/request-password-reset",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Request Password Reset Link",
)
async def request_password_reset(
    schema: PasswordResetRequest,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    session_factory=Depends(get_session_factory),
):
    """Accept a reset request without revealing whether the account exists.

    When e-mail delivery is configured, an active account receives a single-use
    link valid for 30 minutes. The response is identical for unknown addresses.
    Without e-mail delivery no token is generated and the response says so.
    """
    _require_local_auth()
    await rate_limit_service.hit(
        db,
        "reset_ip",
        rate_limit_service.client_ip(request),
        limit=settings.RATE_LIMIT_RESET_PER_IP,
        window_seconds=settings.RATE_LIMIT_RESET_WINDOW_SECONDS,
    )
    await rate_limit_service.hit(
        db,
        "reset_account",
        schema.email,
        limit=settings.RATE_LIMIT_RESET_PER_ACCOUNT,
        window_seconds=settings.RATE_LIMIT_RESET_WINDOW_SECONDS,
        hashed=True,
    )
    if not settings.email_delivery_enabled and settings.EMAIL_BACKEND != "console":
        # No channel can reach the user: a token that is never delivered only adds risk.
        return MessageResponse(
            message=(
                "Request received. Password reset emails are not enabled on PakFind yet; "
                "please contact support to reset your password."
            )
        )
    user = await auth_service.get_user_by_email(db, schema.email)
    if user is not None and user.account_status == "active":
        token = auth_service.generate_password_reset_token(user.id, user.session_version)
        subject, body = email_service.password_reset_email(user.full_name, token)
        email_service.queue(db, to=user.email, subject=subject, body=body, purpose="password_reset")
        await db.commit()
        background.add_task(email_service.deliver_in_background, session_factory)
    return MessageResponse(
        message=(
            "If an account exists for this e-mail address, password reset instructions will arrive shortly."
            if settings.email_delivery_enabled
            else "Request received. Password reset emails are not enabled on PakFind yet; "
            "please contact support to reset your password."
        )
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Confirm Password Reset",
)
async def reset_password(
    schema: PasswordResetConfirm,
    db: AsyncSession = Depends(get_db),
):
    """Validate password reset token and update account password hash."""
    _require_local_auth()
    claims = auth_service.verify_password_reset_token_claims(schema.token)
    user_id = claims[0] if claims else None
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        )

    user = await auth_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found",
        )

    # Single use (audit H-8): the token carries the session version it was
    # issued under, and a successful reset increments that version.
    if claims[1] != int(user.session_version or 0):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        )

    user.hashed_password = hash_password(schema.new_password)
    # A password change must end every existing session for this account.
    await session_service.revoke_all_user_sessions(db, user, reason="password_reset")
    await db.commit()

    return MessageResponse(message="Password successfully reset")


@router.patch("/me", response_model=UserResponse, summary="Update my name or phone number")
async def update_me(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.phone_number is not None:
        new_phone = payload.phone_number or None
        if new_phone != current_user.phone_number:
            current_user.phone_number = new_phone
            current_user.is_phone_verified = False
            await verification_service.cancel_open(db, current_user, "phone_verify")
    await db.commit()
    return current_user


@router.post(
    "/change-password",
    response_model=UserResponse,
    summary="Change my password",
    description="Requires the current password. Ends every other session and returns fresh session cookies.",
)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    _require_local_auth()
    failure_limit = dict(
        limit=settings.RATE_LIMIT_LOGIN_FAILURES_PER_ACCOUNT,
        window_seconds=settings.RATE_LIMIT_LOGIN_FAILURE_WINDOW_SECONDS,
        hashed=True,
    )
    await rate_limit_service.check(db, "login_fail", current_user.email, **failure_limit)
    if not verify_password(payload.current_password, current_user.hashed_password):
        await rate_limit_service.hit(db, "login_fail", current_user.email, **failure_limit)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    if verify_password(payload.new_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The new password must be different")
    current_user.hashed_password = hash_password(payload.new_password)
    await session_service.revoke_all_user_sessions(db, current_user, reason="password_change")
    issued = await session_service.issue_session(db, current_user)
    await db.commit()
    set_auth_cookies(
        response=response,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )
    return current_user



# ---------------------------------------------------------------------------
# Batch 9: one-time codes for e-mail verification, phone verification and
# password reset. Responses never claim delivery beyond what the provider confirmed.
# ---------------------------------------------------------------------------
def _ttl_seconds() -> int:
    return settings.VERIFICATION_CODE_TTL_MINUTES * 60


def _code_ip_limit(request: Request) -> dict:
    return dict(subject=rate_limit_service.client_ip(request), limit=30, window_seconds=3600)


async def _raise_rejected(db: AsyncSession, exc: verification_service.CodeRejected):
    await db.commit()  # keep the counted wrong attempt
    raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post(
    "/email/send-code",
    response_model=CodeSentResponse,
    summary="E-mail a verification code",
    description="Public. Sends a 6-digit code to an unverified account. The answer is the same whether or not "
    "the address belongs to an account, so it cannot be used to discover accounts.",
)
async def send_email_code(
    payload: EmailOnlyRequest,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    session_factory=Depends(get_session_factory),
) -> CodeSentResponse:
    _require_local_auth()
    ip = _code_ip_limit(request)
    await rate_limit_service.hit(db, "code_ip", ip["subject"], limit=ip["limit"], window_seconds=ip["window_seconds"])
    user = await auth_service.get_user_by_email(db, payload.email)
    if (
        user is not None
        and user.account_status == "active"
        and not user.is_email_verified
        and await verification_service.seconds_until_resend(db, user, "email_verify") == 0
    ):
        try:
            await _queue_verification(db, user)
        except HTTPException as exc:
            if exc.status_code != status.HTTP_429_TOO_MANY_REQUESTS:
                raise
        else:
            await db.commit()
            background.add_task(email_service.deliver_in_background, session_factory)
    delivery = _email_delivery_word()
    message = (
        "If this address belongs to an unverified PakFind account, a verification code is on its way."
        if delivery != "not_sent"
        else "E-mail delivery is not enabled on this server yet; please contact support."
    )
    return CodeSentResponse(
        message=message,
        delivery=delivery,
        resend_after_seconds=settings.VERIFICATION_RESEND_COOLDOWN_SECONDS,
        expires_in_seconds=_ttl_seconds(),
    )


@router.post("/email/verify-code", response_model=UserResponse, summary="Verify an e-mail address with its code")
async def verify_email_code(
    payload: EmailCodeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    _require_local_auth()
    ip = _code_ip_limit(request)
    await rate_limit_service.hit(db, "code_check_ip", ip["subject"], limit=60, window_seconds=3600)
    user = await auth_service.get_user_by_email(db, payload.email)
    if user is None:
        raise HTTPException(status_code=400, detail="The code is incorrect or has expired. Request a new code.")
    if user.is_email_verified:
        # No account data for a request that did not prove anything (only the address was given).
        raise CodedHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This e-mail address is already verified. You can log in.",
            error_code="already_verified",
        )
    try:
        await verification_service.check(db, user, "email_verify", payload.code, user.email, consume=True)
    except verification_service.CodeRejected as exc:
        await _raise_rejected(db, exc)
    user.is_email_verified = True
    await db.commit()
    return user


@router.post(
    "/phone/send-code",
    response_model=CodeSentResponse,
    summary="Send a phone verification code by SMS (signed in)",
    description="Sends a 6-digit code to the account's Pakistani mobile number through the configured SMS "
    "provider. 503 when SMS is not configured; 502 when the provider refused the message.",
)
async def send_phone_code(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CodeSentResponse:
    if not current_user.phone_number:
        raise HTTPException(status_code=400, detail="Add a mobile number to your profile first.")
    if current_user.is_phone_verified:
        raise HTTPException(status_code=409, detail="This mobile number is already verified.")
    try:
        from app.core.phone import normalize_pk_mobile

        phone = normalize_pk_mobile(current_user.phone_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    code = await verification_service.issue(db, current_user, "phone_verify", phone)
    body = (
        f"PakFind code: {code}. Valid for {settings.VERIFICATION_CODE_TTL_MINUTES} minutes. "
        "Do not share it with anyone."
    )
    try:
        result = await sms_service.send(db, to=phone, body=body, purpose="phone_verify", user_id=current_user.id)
    except sms_service.SmsUnavailable:
        await verification_service.cancel_open(db, current_user, "phone_verify")
        await db.commit()
        raise HTTPException(status_code=503, detail="SMS verification is not available on this server yet.")
    except sms_service.SmsError:
        await verification_service.cancel_open(db, current_user, "phone_verify")
        await db.commit()
        raise HTTPException(status_code=502, detail="The SMS provider did not accept the message. Try again later.")
    await db.commit()
    return CodeSentResponse(
        message=(
            "The SMS provider accepted the code for delivery."
            if result.status == "accepted"
            else "Development server: the SMS was written to the server log, not sent."
        ),
        delivery=result.status,
        destination=mask_phone(phone),
        resend_after_seconds=settings.VERIFICATION_RESEND_COOLDOWN_SECONDS,
        expires_in_seconds=_ttl_seconds(),
    )


@router.post("/phone/verify-code", response_model=UserResponse, summary="Verify my mobile number with its code")
async def verify_phone_code(
    payload: PhoneCodeRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if current_user.is_phone_verified:
        return current_user
    if not current_user.phone_number:
        raise HTTPException(status_code=400, detail="Add a mobile number to your profile first.")
    try:
        await verification_service.check(
            db, current_user, "phone_verify", payload.code, current_user.phone_number, consume=True
        )
    except verification_service.CodeRejected as exc:
        await _raise_rejected(db, exc)
    current_user.is_phone_verified = True
    await db.commit()
    return current_user


@router.post(
    "/password/forgot",
    response_model=CodeSentResponse,
    summary="E-mail a password reset code",
    description="Public. Same answer whether or not the account exists.",
)
async def forgot_password(
    payload: EmailOnlyRequest,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    session_factory=Depends(get_session_factory),
) -> CodeSentResponse:
    _require_local_auth()
    await rate_limit_service.hit(
        db, "reset_ip", rate_limit_service.client_ip(request),
        limit=settings.RATE_LIMIT_RESET_PER_IP, window_seconds=settings.RATE_LIMIT_RESET_WINDOW_SECONDS,
    )
    delivery = _email_delivery_word()
    if delivery != "not_sent":
        user = await auth_service.get_user_by_email(db, payload.email)
        if (
            user is not None
            and user.account_status == "active"
            and await verification_service.seconds_until_resend(db, user, "password_reset") == 0
        ):
            try:
                code = await verification_service.issue(db, user, "password_reset", user.email)
            except HTTPException as exc:
                if exc.status_code != status.HTTP_429_TOO_MANY_REQUESTS:
                    raise
            else:
                subject, body, html_body = email_service.password_reset_code_email(user.full_name, code)
                email_service.queue(db, to=user.email, subject=subject, body=body, html_body=html_body, purpose="password_reset")
                await db.commit()
                background.add_task(email_service.deliver_in_background, session_factory)
    return CodeSentResponse(
        message=(
            "If an account exists for this address, a reset code is on its way."
            if delivery != "not_sent"
            else "Password reset e-mails are not enabled on this server yet; please contact support."
        ),
        delivery=delivery,
        resend_after_seconds=settings.VERIFICATION_RESEND_COOLDOWN_SECONDS,
        expires_in_seconds=_ttl_seconds(),
    )


@router.post(
    "/password/verify-code",
    response_model=MessageResponse,
    summary="Check a password reset code before choosing a new password",
    description="Does not use up the code; wrong entries count towards the attempt limit.",
)
async def verify_password_reset_code(
    payload: EmailCodeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    _require_local_auth()
    await rate_limit_service.hit(db, "code_check_ip", rate_limit_service.client_ip(request), limit=60, window_seconds=3600)
    user = await auth_service.get_user_by_email(db, payload.email)
    if user is None or user.account_status != "active":
        raise HTTPException(status_code=400, detail="The code is incorrect or has expired. Request a new code.")
    try:
        await verification_service.check(db, user, "password_reset", payload.code, user.email, consume=False)
    except verification_service.CodeRejected as exc:
        await _raise_rejected(db, exc)
    await db.commit()
    return MessageResponse(message="Code accepted. Choose a new password.")


@router.post("/password/reset", response_model=MessageResponse, summary="Set a new password with a reset code")
async def reset_password_with_code(
    payload: PasswordResetWithCode,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    _require_local_auth()
    await rate_limit_service.hit(db, "code_check_ip", rate_limit_service.client_ip(request), limit=60, window_seconds=3600)
    user = await auth_service.get_user_by_email(db, payload.email)
    if user is None or user.account_status != "active":
        raise HTTPException(status_code=400, detail="The code is incorrect or has expired. Request a new code.")
    try:
        await verification_service.check(db, user, "password_reset", payload.code, user.email, consume=True)
    except verification_service.CodeRejected as exc:
        await _raise_rejected(db, exc)
    user.hashed_password = hash_password(payload.new_password)
    # Receiving the code proves control of the mailbox, so the address counts as verified.
    user.is_email_verified = True
    await session_service.revoke_all_user_sessions(db, user, reason="password_reset")
    await db.commit()
    return MessageResponse(message="Password changed. Sign in with your new password.")
