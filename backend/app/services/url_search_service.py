"""Product URL Search Service with Strict SSRF Protection.

Fetches public product URLs safely, extracts title/description/image metadata,
and searches PakFind's verified catalog for matching local or brand products.
Never claims external prices or stock are verified by PakFind.
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
from typing import List, Optional
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import HTTPException, status
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.schemas.search import ProductSearchSummary, SearchFilterParams
from app.services import search_service

_MAX_REDIRECTS = 3
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_META_RE = re.compile(
    r'<meta\s+[^>]*?(?:property|name)=["\']([^"\']+)["\'][^>]*?content=["\']([^"\']*)["\'][^>]*?>',
    re.IGNORECASE | re.DOTALL,
)
_META_REV_RE = re.compile(
    r'<meta\s+[^>]*?content=["\']([^"\']*)["\'][^>]*?(?:property|name)=["\']([^"\']+)["\'][^>]*?>',
    re.IGNORECASE | re.DOTALL,
)
_JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


class UrlSearchRequest(BaseModel):
    url: HttpUrl
    city: Optional[str] = Field(default=None, max_length=100)
    page_size: int = Field(default=10, ge=1, le=30)


class ExtractedUrlMetadata(BaseModel):
    final_url: str
    domain: str
    title: Optional[str] = None
    description: Optional[str] = None
    brand: Optional[str] = None
    image_url: Optional[str] = None
    extracted_price_text: Optional[str] = None
    extracted_currency: Optional[str] = None


class UrlSearchResponse(BaseModel):
    status: str
    metadata: ExtractedUrlMetadata
    search_query_used: str
    external_price_verified: bool = False
    disclaimer: str
    items: List[ProductSearchSummary] = Field(default_factory=list)
    total: int = 0


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(raw_url: str) -> str:
    """Validate scheme, hostname, and resolved IPs to block SSRF attacks."""
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only public http:// or https:// URLs are allowed.",
        )

    host = parsed.hostname.strip().lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Internal or local hostnames are blocked.",
        )

    # Check literal IP first
    try:
        if _is_forbidden_ip(host):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Private, loopback, or link-local IP addresses are blocked.",
            )
    except ValueError:
        pass  # Hostname, resolve via DNS below

    try:
        addr_info = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not resolve target hostname.",
        )

    if not addr_info:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Target hostname resolved to no addresses.")

    for entry in addr_info:
        ip_str = entry[4][0]
        if _is_forbidden_ip(ip_str):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target hostname resolves to a restricted/private IP address.",
            )

    return raw_url


def extract_html_metadata(html_text: str, final_url: str) -> ExtractedUrlMetadata:
    parsed = urlparse(final_url)
    domain = (parsed.hostname or "").lower()

    meta_map: dict[str, str] = {}
    for k, v in _META_RE.findall(html_text):
        meta_map.setdefault(k.lower().strip(), html.unescape(v.strip()))
    for v, k in _META_REV_RE.findall(html_text):
        meta_map.setdefault(k.lower().strip(), html.unescape(v.strip()))

    title = meta_map.get("og:title") or meta_map.get("twitter:title")
    if not title:
        m = _TITLE_RE.search(html_text)
        if m:
            title = html.unescape(re.sub(r"\s+", " ", m.group(1)).strip())

    description = meta_map.get("og:description") or meta_map.get("description")
    image_url = meta_map.get("og:image") or meta_map.get("twitter:image")
    brand = meta_map.get("product:brand") or meta_map.get("og:site_name")
    extracted_price = meta_map.get("product:price:amount") or meta_map.get("og:price:amount")
    extracted_currency = meta_map.get("product:price:currency") or meta_map.get("og:price:currency")

    for block in _JSON_LD_RE.findall(html_text):
        try:
            data = json.loads(block.strip())
            nodes = data if isinstance(data, list) else [data]
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                t = node.get("@type")
                if t == "Product" or (isinstance(t, list) and "Product" in t):
                    title = title or (str(node["name"]).strip() if node.get("name") else None)
                    description = description or (
                        str(node["description"]).strip() if node.get("description") else None
                    )
                    b = node.get("brand")
                    if isinstance(b, dict) and b.get("name"):
                        brand = brand or str(b["name"]).strip()
                    elif isinstance(b, str):
                        brand = brand or b.strip()
                    offers = node.get("offers")
                    offer_obj = offers[0] if isinstance(offers, list) and offers else offers
                    if isinstance(offer_obj, dict):
                        if not extracted_price and offer_obj.get("price") is not None:
                            extracted_price = str(offer_obj["price"]).strip()
                        if not extracted_currency and offer_obj.get("priceCurrency"):
                            extracted_currency = str(offer_obj["priceCurrency"]).strip().upper()
        except Exception:
            continue

    return ExtractedUrlMetadata(
        final_url=final_url,
        domain=domain,
        title=title[:200] if title else None,
        description=description[:500] if description else None,
        brand=brand[:100] if brand else None,
        image_url=image_url[:500] if image_url else None,
        extracted_price_text=extracted_price[:40] if extracted_price else None,
        extracted_currency=extracted_currency[:10] if extracted_currency else None,
    )


async def _safe_fetch_html(start_url: str) -> tuple[str, str]:
    current_url = validate_public_url(start_url)
    timeout = httpx.Timeout(settings.URL_SEARCH_TIMEOUT_SECONDS)

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            validate_public_url(current_url)
            async with client.stream(
                "GET",
                current_url,
                headers={"User-Agent": "PakFindUrlDiscoveryBot/1.0"},
            ) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        break
                    current_url = urljoin(current_url, loc)
                    continue

                if resp.status_code >= 400:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail=f"External URL returned HTTP {resp.status_code}.",
                    )

                ctype = (resp.headers.get("content-type") or "").lower()
                if "text/html" not in ctype and "application/xhtml" not in ctype:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Target URL did not return an HTML page.",
                    )

                chunks: List[bytes] = []
                total_bytes = 0
                async for chunk in resp.aiter_bytes(chunk_size=16384):
                    total_bytes += len(chunk)
                    if total_bytes > settings.URL_SEARCH_MAX_BYTES:
                        chunks.append(chunk[: settings.URL_SEARCH_MAX_BYTES - (total_bytes - len(chunk))])
                        break
                    chunks.append(chunk)

                raw_html = b"".join(chunks).decode("utf-8", errors="replace")
                return raw_html, str(resp.url)

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Too many redirects when fetching external URL.",
    )


async def search_by_product_url(
    db: AsyncSession,
    payload: UrlSearchRequest,
) -> UrlSearchResponse:
    raw_url = str(payload.url)
    html_text, final_url = await _safe_fetch_html(raw_url)
    meta = extract_html_metadata(html_text, final_url)

    # Derive search query from extracted title or URL path slug
    query_parts: List[str] = []
    if meta.title:
        # Take clean alphanumeric words from title (limit to first 6 words to avoid noisy matches)
        words = re.findall(r"[A-Za-z0-9]+", meta.title)
        query_parts = words[:6]
    if not query_parts:
        path_words = re.findall(r"[A-Za-z0-9]+", urlparse(final_url).path)
        query_parts = path_words[-5:]

    search_query = " ".join(query_parts).strip()
    items: List[ProductSearchSummary] = []
    total = 0

    if search_query:
        res = await search_service.search_products(
            db,
            SearchFilterParams(
                query=search_query,
                city=payload.city,
                page=1,
                page_size=payload.page_size,
            ),
        )
        items = res.items
        total = res.total

    return UrlSearchResponse(
        status="ok",
        metadata=meta,
        search_query_used=search_query,
        external_price_verified=False,
        disclaimer=(
            "External URL metadata is informational only; prices and stock on external sites "
            "are not verified by PakFind."
        ),
        items=items,
        total=total,
    )
