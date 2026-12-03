"""Transactional e-mail: outbox, delivery backends and retries (Batch 6, D-9 boundary).

Why this exists: the roadmap requires e-mail verification and password reset
(milestone 5), which cannot work without delivering a link to the user. The owner's
experimental local code (backup/local-2026-11-10) started an SMTP sender; this module
implements that need completely, using only the Python standard library.

* ``queue()`` adds an ``email_outbox`` row inside the caller's transaction, so an
  e-mail exists only if the event that caused it was committed.
* ``deliver_pending()`` sends due rows (``FOR UPDATE SKIP LOCKED``, safe with several
  workers), retries failures with exponential back-off up to EMAIL_MAX_ATTEMPTS and
  wipes the body after delivery because it can contain one-time links.
* Backends: ``smtp`` (any provider: host/port/user/password/sender from env),
  ``console`` (development only: logs the message instead of sending; status
  ``logged``) and ``disabled`` (nothing is sent; status ``skipped``).
* Retries for rows left pending (e.g. provider outage) run with
  ``python -m app.cli send-emails`` from a scheduler (cron / platform job).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from typing import Callable, Optional

from cryptography.fernet import Fernet, InvalidToken

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.email import EmailOutbox

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AsyncSession]


# ---------------------------------------------------------------------------
# Bodies at rest are encrypted (Batch 10). An outbox row waits for delivery and may be
# retried for a while; its body can contain a one-time code, so it is stored encrypted
# with a key derived from SECRET_KEY and wiped after delivery. Subjects never contain codes.
_SEAL_PREFIX = "enc1:"


def _fernet() -> Fernet:
    key = hashlib.sha256(b"pakfind-email-outbox:" + settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def seal(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    return _SEAL_PREFIX + _fernet().encrypt(text.encode()).decode()


def unseal(stored: Optional[str]) -> Optional[str]:
    """Decrypt a stored body. Rows written before Batch 10 are plain text and returned as is."""
    if stored is None or not stored.startswith(_SEAL_PREFIX):
        return stored
    try:
        return _fernet().decrypt(stored[len(_SEAL_PREFIX):].encode()).decode()
    except InvalidToken as exc:  # SECRET_KEY changed while the row was pending
        raise RuntimeError("Stored e-mail body cannot be decrypted (SECRET_KEY changed?)") from exc


def queue(
    db: AsyncSession, *, to: str, subject: str, body: str, purpose: str, html_body: Optional[str] = None
) -> EmailOutbox:
    """Add an e-mail to the outbox in the caller's transaction (no commit). Bodies are encrypted."""
    entry = EmailOutbox(
        to_address=to,
        subject=subject[:200],
        body_text=seal(body),
        body_html=seal(html_body),
        purpose=purpose,
        status="pending",
    )
    db.add(entry)
    return entry


def _from_header() -> str:
    """'PakFind <noreply@…>' unless SMTP_SENDER already carries a display name."""
    sender = settings.SMTP_SENDER or ""
    name, address = parseaddr(sender)
    return sender if name else formataddr((settings.EMAIL_FROM_NAME, address or sender))


def frontend_link(path: str, token: str) -> str:
    return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/{path.lstrip('/')}?token={token}"


def _send_smtp(entry: EmailOutbox) -> None:
    message = EmailMessage()
    message["Subject"] = entry.subject
    message["From"] = _from_header()
    message["To"] = entry.to_address
    message["Message-ID"] = make_msgid(domain=(parseaddr(settings.SMTP_SENDER or "")[1] or "pakfind").split("@")[-1])
    message.set_content(unseal(entry.body_text) or "")  # plain-text part (fallback)
    html_part = unseal(entry.body_html)
    if html_part:
        message.add_alternative(html_part, subtype="html")
    timeout = settings.SMTP_TIMEOUT_SECONDS
    if settings.SMTP_SECURITY == "ssl":
        server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=timeout,
                                  context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=timeout)
    with server:
        if settings.SMTP_SECURITY == "starttls":
            server.starttls(context=ssl.create_default_context())
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(message)


def smtp_diagnose() -> list[tuple[str, bool, str]]:
    """Walk through the SMTP conversation step by step without sending anything.

    Used by ``python -m app.cli send-test-email`` when sending fails, so the owner can see
    *where* it breaks (network, TLS, login). Never prints or returns the password.
    """
    import socket

    steps: list[tuple[str, bool, str]] = []
    host, port, timeout = settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_TIMEOUT_SECONDS
    try:
        addresses = sorted({info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
        steps.append(("Find the server address (DNS)", True, ", ".join(addresses[:3])))
    except OSError as exc:
        steps.append(("Find the server address (DNS)", False, f"{type(exc).__name__}: {exc}"))
        return steps
    try:
        raw = socket.create_connection((host, port), timeout=timeout)
        raw.close()
        steps.append((f"Open a network connection to port {port}", True, "connected"))
    except OSError as exc:
        steps.append((f"Open a network connection to port {port}", False, f"{type(exc).__name__}: {exc}"))
        return steps
    try:
        if settings.SMTP_SECURITY == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=timeout)
        steps.append(("Receive the server greeting" + (" over SSL" if settings.SMTP_SECURITY == "ssl" else ""), True,
                      f"EHLO name used by this computer: {server.local_hostname!r}"))
    except Exception as exc:
        steps.append(("Receive the server greeting" + (" over SSL" if settings.SMTP_SECURITY == "ssl" else ""), False,
                      f"{type(exc).__name__}: {exc}"))
        return steps
    try:
        with server:
            code, _ = server.ehlo()
            steps.append(("Say hello (EHLO)", code == 250, f"reply {code}"))
            if settings.SMTP_SECURITY == "starttls":
                try:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                    steps.append(("Switch to encryption (STARTTLS)", True, "ok"))
                except Exception as exc:
                    steps.append(("Switch to encryption (STARTTLS)", False, f"{type(exc).__name__}: {exc}"))
                    return steps
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                try:
                    server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                    steps.append(("Log in with SMTP_USER / SMTP_PASSWORD", True, "accepted"))
                except smtplib.SMTPAuthenticationError as exc:
                    reply = exc.smtp_error.decode(errors="replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error)
                    steps.append(("Log in with SMTP_USER / SMTP_PASSWORD", False, f"refused ({exc.smtp_code}): {reply[:200]}"))
                except Exception as exc:
                    steps.append(("Log in with SMTP_USER / SMTP_PASSWORD", False, f"{type(exc).__name__}: {exc}"))
            else:
                steps.append(("Log in with SMTP_USER / SMTP_PASSWORD", False, "SMTP_USER or SMTP_PASSWORD is empty in .env"))
    except Exception as exc:
        steps.append(("Talk to the server", False, f"{type(exc).__name__}: {exc}"))
    return steps


def _deliver_one(entry: EmailOutbox) -> str:
    """Deliver through the configured backend; returns the final status. Raises on SMTP failure."""
    backend = settings.EMAIL_BACKEND
    if backend == "smtp":
        if not settings.email_delivery_enabled:
            raise RuntimeError("SMTP is selected but SMTP_HOST/SMTP_SENDER are not configured")
        _send_smtp(entry)
        return "sent"
    if backend == "console":
        if settings.is_development:
            logger.warning("[console e-mail] to=%s subject=%s\n%s", entry.to_address, entry.subject, unseal(entry.body_text))
        else:  # never print one-time links outside development
            logger.info("[console e-mail] to=%s subject=%s (body withheld)", entry.to_address, entry.subject)
        return "logged"
    return "skipped"


async def deliver_pending(session_factory: SessionFactory, limit: int = 20) -> dict[str, int]:
    """Deliver due outbox rows. Returns counts by resulting status."""
    counts: dict[str, int] = {}
    async with session_factory() as db:
        now = datetime.now(timezone.utc)
        rows = (
            await db.execute(
                select(EmailOutbox)
                .where(EmailOutbox.status == "pending", EmailOutbox.next_attempt_at <= now)
                .order_by(EmailOutbox.created_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).scalars().all()
        for entry in rows:
            entry.attempts += 1
            try:
                result = await asyncio.to_thread(_deliver_one, entry)
            except Exception as exc:  # network/provider errors are recorded, never raised to users
                entry.last_error = f"{type(exc).__name__}: {exc}"[:500]
                if entry.attempts >= settings.EMAIL_MAX_ATTEMPTS:
                    entry.status = "failed"
                    entry.body_text = None
                    entry.body_html = None
                else:
                    entry.next_attempt_at = now + timedelta(minutes=2 ** entry.attempts)
                logger.warning("E-mail %s delivery attempt %s failed: %s", entry.id, entry.attempts, entry.last_error)
                if settings.is_development:
                    try:
                        logger.warning(
                            "[DEV EMAIL FALLBACK - SMTP unavailable] to=%s subject=%s\n%s",
                            entry.to_address,
                            entry.subject,
                            unseal(entry.body_text),
                        )
                    except Exception:
                        pass
                key = "retry" if entry.status == "pending" else "failed"
                counts[key] = counts.get(key, 0) + 1
                continue
            entry.status = result
            entry.sent_at = datetime.now(timezone.utc)
            entry.last_error = None
            entry.body_text = None  # one-time codes and links must not stay in the database
            entry.body_html = None
            counts[result] = counts.get(result, 0) + 1
        await db.commit()
    return counts


async def deliver_in_background(session_factory: SessionFactory) -> None:
    """Background-task entry point: delivery problems are logged, never raised."""
    try:
        await deliver_pending(session_factory)
    except Exception:  # pragma: no cover - defensive
        logger.exception("E-mail delivery run failed")


def verification_email(name: str, token: str) -> tuple[str, str]:
    link = frontend_link("verify-email", token)
    return (
        "Verify your PakFind e-mail address",
        f"Assalam-o-Alaikum {name},\n\nPlease confirm your e-mail address for PakFind by opening this link "
        f"(valid for 24 hours):\n\n{link}\n\nIf you did not create a PakFind account, ignore this message.\n",
    )


def password_reset_email(name: str, token: str) -> tuple[str, str]:
    link = frontend_link("reset-password", token)
    return (
        "Reset your PakFind password",
        f"Assalam-o-Alaikum {name},\n\nSomeone (hopefully you) asked to reset your PakFind password. Open this "
        f"link within 30 minutes to choose a new password:\n\n{link}\n\nThe link works once. If you did not ask "
        "for this, you can ignore this e-mail; your password stays the same.\n",
    )


def _html_email(*, title: str, greeting: str, intro: str, code: str, note: str, footer: str) -> str:
    """Branded, table-based HTML (works in Gmail, Outlook and phone mail apps). All text is escaped."""
    e = html.escape
    spaced = " ".join(code)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title></head>
<body style="margin:0;padding:0;background:#FAF8F1;font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#26332D;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#FAF8F1;padding:32px 12px;">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#FFFDF8;border:1px solid #E4E6DC;border-radius:20px;">
<tr><td style="padding:28px 32px 8px;">
<table role="presentation" cellpadding="0" cellspacing="0"><tr>
<td style="width:36px;height:36px;background:#245B43;border-radius:10px;color:#FFFDF8;font-weight:800;font-size:20px;text-align:center;line-height:36px;">p</td>
<td style="padding-left:10px;font-size:22px;font-weight:800;color:#26332D;">Pak<span style="color:#245B43;">Find</span></td>
</tr></table></td></tr>
<tr><td style="padding:16px 32px 0;">
<h1 style="margin:0 0 12px;font-size:22px;line-height:1.3;color:#26332D;">{e(title)}</h1>
<p style="margin:0 0 8px;font-size:16px;line-height:1.6;">{e(greeting)}</p>
<p style="margin:0 0 20px;font-size:16px;line-height:1.6;color:#435049;">{e(intro)}</p>
</td></tr>
<tr><td align="center" style="padding:0 32px;">
<div style="background:#DDF1E3;border-radius:14px;padding:18px 12px;font-size:32px;font-weight:800;letter-spacing:8px;color:#163A2A;font-family:Consolas,Menlo,monospace;" aria-label="Your code is {e(spaced)}">{e(code)}</div>
</td></tr>
<tr><td style="padding:20px 32px 8px;">
<p style="margin:0 0 12px;font-size:14px;line-height:1.6;color:#435049;">{e(note)}</p>
<p style="margin:0;font-size:14px;line-height:1.6;color:#5C6962;">{e(footer)}</p>
</td></tr>
<tr><td style="padding:20px 32px 28px;border-top:1px solid #E4E6DC;font-size:12px;color:#5C6962;">
PakFind &middot; Find products from Pakistani shops and brands.<br>This is an automatic message; replies are not read.
</td></tr>
</table></td></tr></table></body></html>"""


def verification_code_email(name: str, code: str) -> tuple[str, str, str]:
    """(subject, plain text, HTML). The subject carries no code, so codes never sit in mailbox
    previews or in the outbox table."""
    minutes = settings.VERIFICATION_CODE_TTL_MINUTES
    title = "Verify your PakFind account"
    greeting = f"Assalam-o-Alaikum {name},"
    intro = "Thank you for creating a PakFind account. Enter this code on the verification screen to confirm your e-mail address:"
    note = f"The code is valid for {minutes} minutes and works once. After 5 wrong attempts, request a new code. PakFind staff will never ask you for this code."
    footer = "If you did not create a PakFind account, you can ignore this e-mail; nothing will happen."
    text = f"{greeting}\n\n{intro}\n\n    {code}\n\n{note}\n\n{footer}\n\nPakFind\n"
    return "Verify Your PakFind Account", text, _html_email(title=title, greeting=greeting, intro=intro, code=code, note=note, footer=footer)


def password_reset_code_email(name: str, code: str) -> tuple[str, str, str]:
    minutes = settings.VERIFICATION_CODE_TTL_MINUTES
    title = "Reset your PakFind password"
    greeting = f"Assalam-o-Alaikum {name},"
    intro = "We received a request to reset the password of your PakFind account. Enter this code to choose a new password:"
    note = f"The code is valid for {minutes} minutes and works once. Resetting signs you out on every device."
    footer = "If you did not ask for this, ignore this e-mail; your password stays the same."
    text = f"{greeting}\n\n{intro}\n\n    {code}\n\n{note}\n\n{footer}\n\nPakFind\n"
    return "Reset Your PakFind Password", text, _html_email(title=title, greeting=greeting, intro=intro, code=code, note=note, footer=footer)
