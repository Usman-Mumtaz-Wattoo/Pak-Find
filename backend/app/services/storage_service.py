"""Local Secure Private Document Storage Service.

Enforces:
- Strict type allowlist (JPEG, PNG, PDF) checked against the file's own magic
  bytes, not only the client-declared Content-Type (audit M-2)
- Size limits enforced while streaming the upload (never reads unbounded data)
- Storage path traversal prevention
- Storage outside public web root; nothing here is served by a public URL
"""

import hashlib
import re
import uuid
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, UploadFile, status

from app.core.config import settings

ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "application/pdf",
}

MAX_FILE_SIZE_BYTES = settings.MAX_SELLER_DOCUMENT_BYTES  # 5 MB by default

# Root storage directory outside web root: backend/storage/private_documents
STORAGE_ROOT = (Path(__file__).resolve().parent.parent.parent / "storage" / "private_documents").resolve()
# Financial evidence (commission payment receipts) lives in its own private area.
EVIDENCE_ROOT = (Path(__file__).resolve().parent.parent.parent / "storage" / "commission_evidence").resolve()

_CHUNK = 64 * 1024


def detect_mime(data: bytes) -> Optional[str]:
    """Identify JPEG, PNG or PDF from leading bytes. Anything else returns None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"%PDF"):
        return "application/pdf"
    return None


async def read_upload_limited(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an upload in chunks, stopping as soon as it exceeds ``max_bytes``."""
    chunks = []
    total = 0
    while True:
        chunk = await upload.read(_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File size exceeds maximum permitted limit of {max_bytes // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def validated_type(file_bytes: bytes, declared_mime: str) -> str:
    """Return the real type; reject unknown content or a declared type that does not match."""
    declared = (declared_mime or "").lower().split(";")[0].strip()
    if declared not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{declared_mime}'. Allowed types: JPEG, PNG, PDF",
        )
    actual = detect_mime(file_bytes)
    if actual is None or actual != declared:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match an allowed type (JPEG, PNG, PDF).",
        )
    return actual


def save_evidence_file(file_bytes: bytes, original_filename: str) -> tuple[str, str]:
    """Persist already-validated evidence bytes. Returns (storage_key, sha256)."""
    EVIDENCE_ROOT.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}_{_sanitize_filename(original_filename)}"
    (EVIDENCE_ROOT / name).write_bytes(file_bytes)
    return f"evidence/{name}", hashlib.sha256(file_bytes).hexdigest()


def get_evidence_path(storage_key: str) -> Path:
    if not storage_key or not storage_key.startswith("evidence/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage key")
    target = (EVIDENCE_ROOT / storage_key[len("evidence/"):]).resolve()
    try:
        target.relative_to(EVIDENCE_ROOT)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Access denied: Path traversal attempt detected")
    if not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence file not found on storage")
    return target


def _sanitize_filename(filename: str) -> str:
    """Sanitize original filename to prevent path injection."""
    clean = re.sub(r"[^\w\.-]", "_", Path(filename).name)
    return clean[:100] if clean else "document"


def safe_download_name(filename: str) -> str:
    """A download filename with no quotes, separators or control characters (audit L-5)."""
    return _sanitize_filename(filename or "document")


def save_private_document(
    file_bytes: bytes,
    original_filename: str,
    mime_type: str,
) -> str:
    """Validate and persist private document bytes to secure storage.

    Args:
        file_bytes: Raw file content bytes.
        original_filename: Client-provided original file name.
        mime_type: Declared or detected MIME content type.

    Returns:
        String identifier storage key (e.g. 'private_docs/{uuid}_{filename}').

    Raises:
        HTTPException 400: If MIME type disallowed or file exceeds 5MB.
    """
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File size exceeds maximum permitted limit of 5 MB",
        )
    validated_type(file_bytes, mime_type)

    # Ensure storage root exists
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)

    safe_name = _sanitize_filename(original_filename)
    unique_filename = f"{uuid.uuid4().hex}_{safe_name}"
    target_file = STORAGE_ROOT / unique_filename

    target_file.write_bytes(file_bytes)

    # Return logical storage key
    return f"private_docs/{unique_filename}"


def get_private_document_path(storage_key: str) -> Path:
    """Resolve storage key to a secure local Path, enforcing directory traversal guards.

    Args:
        storage_key: Logical storage key.

    Returns:
        Resolved Path to the private document.

    Raises:
        HTTPException 400: If path traversal or invalid key is detected.
        HTTPException 404: If file does not exist.
    """
    if not storage_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage key",
        )

    # Strip prefix
    relative_part = storage_key
    for prefix in ("private_docs/", "private_docs\\"):
        if relative_part.startswith(prefix):
            relative_part = relative_part[len(prefix):]

    # Resolve target
    resolved_root = STORAGE_ROOT.resolve()
    target_path = (STORAGE_ROOT / relative_part).resolve()

    # Directory traversal prevention
    try:
        target_path.relative_to(resolved_root)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Access denied: Path traversal attempt detected",
        )

    if not target_path.exists() or not target_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested document file not found on storage",
        )

    return target_path
