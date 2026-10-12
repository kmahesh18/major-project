"""Bhoonidhi STAC API client and audit utilities.

Safe authentication with token caching, rate-limited bounded STAC searches,
and metadata-only catalogue auditing. Never logs or leaks credentials.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import shutil
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.client import IncompleteRead
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cloudremoval.settings import Settings, external_path, get_settings

logger = logging.getLogger(__name__)

API_ROOT = "https://bhoonidhi-api.nrsc.gov.in"
TOKEN_URL = f"{API_ROOT}/auth/token"
SEARCH_URL = f"{API_ROOT}/data/search"
COLLECTIONS_URL = f"{API_ROOT}/data/collections"
DOWNLOAD_URL = f"{API_ROOT}/download"

DEFAULT_TIMEOUT = 30
DEFAULT_ATTEMPTS = 5
TOKEN_EXPIRY_SKEW_SECONDS = 90
MAX_RETRY_DELAY_SECONDS = 60.0
SEARCH_INTERVAL_SECONDS = 0.35  # ~3 requests/second max
MAX_API_DATE_RANGE_DAYS = 365
DOWNLOAD_CHUNK_SIZE = 1024 * 1024


class _SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != "https":
            raise BhoonidhiError("Refusing a non-HTTPS API redirect")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urlsplit(req.full_url).netloc != urlsplit(newurl).netloc:
            for header in ("Authorization", "Cookie"):
                redirected.remove_header(header)
        return redirected


urlopen = build_opener(_SafeRedirect()).open


def retry_delay(header: Optional[str], fallback: float) -> float:
    """Respect numeric and HTTP-date Retry-After; stop if it exceeds our budget."""
    try:
        wait = float(header) if header else fallback
    except ValueError:
        try:
            wait = parsedate_to_datetime(header).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            wait = fallback
    if not math.isfinite(wait):
        wait = fallback
    if wait > MAX_RETRY_DELAY_SECONDS:
        raise BhoonidhiError("Server requested a longer cooldown; retry later")
    return max(0.0, wait)

# Known Collections
COLLECTION_LISS4_RS2A = "ResourceSat-2A_LISS4-MX70_L2"
COLLECTION_LISS4_RS2 = "ResourceSat-2_LISS4-MX70_L2"
COLLECTION_SAR_EOS04_L2A = "EOS-04_SAR-MRS_L2A"
COLLECTION_SAR_EOS04_L2B = "EOS-04_SAR-MRS_L2B"
COLLECTION_SAR_EOS04_FRS1_L2A = "EOS-04_SAR-FRS1_L2A"
# Backwards-compatible alias for callers that used the earlier single-SAR
# audit. New audits should query the three collections independently.
COLLECTION_SAR_EOS04 = COLLECTION_SAR_EOS04_L2B
COLLECTIONS_SAR_EOS04 = (
    COLLECTION_SAR_EOS04_L2A,
    COLLECTION_SAR_EOS04_L2B,
    COLLECTION_SAR_EOS04_FRS1_L2A,
)


class BhoonidhiError(RuntimeError):
    """Base exception for Bhoonidhi API errors."""


class BhoonidhiAuthError(BhoonidhiError):
    """Authentication failure."""


class BhoonidhiHTTPError(BhoonidhiError):
    """HTTP error with status code and safe message."""

    def __init__(self, status_code: int, message: str, retry_after: Optional[float] = None):
        self.status_code = status_code
        self.retry_after = retry_after
        super().__init__(message)


def redact_url(value: str) -> str:
    """Remove query strings/fragments that may contain signed URL secrets."""
    try:
        parsed = urlsplit(str(value))
        if not parsed.scheme or not parsed.netloc:
            return str(value)
        return urlunsplit((parsed.scheme, parsed.netloc.rsplit("@", 1)[-1], parsed.path, "", ""))
    except Exception:
        return "<redacted-url>"


_SENSITIVE_KEY_PARTS = (
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "cookie",
    "password",
    "secret",
    "userid",
    "user_id",
    "username",
)


def redact_catalogue_payload(value: Any) -> Any:
    """Return a JSON-safe catalogue object without auth or signed URL material.

    STAC responses are useful evidence and are persisted outside Git, but an
    API response can contain a signed asset URL or an unexpected token field.
    This recursive sanitizer is applied before catalogue JSON is written or
    included in an error message.
    """
    if isinstance(value, dict):
        safe: Dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            key_lower = key_text.lower()
            if any(part in key_lower for part in _SENSITIVE_KEY_PARTS):
                safe[key_text] = "<redacted>"
            elif key_lower in {"href", "url", "uri"} and isinstance(item, str):
                safe[key_text] = redact_url(item)
            else:
                safe[key_text] = redact_catalogue_payload(item)
        return safe
    if isinstance(value, list):
        return [redact_catalogue_payload(item) for item in value]
    if isinstance(value, tuple):
        return [redact_catalogue_payload(item) for item in value]
    if isinstance(value, str) and value.startswith(("https://", "http://")):
        return redact_url(value)
    return value


def _parse_query_datetime(value: str, end_of_day: bool = False) -> datetime:
    """Parse a date or RFC3339 timestamp as an aware UTC datetime."""
    text = str(value).strip()
    if len(text) == 10:
        text = f"{text}T{'23:59:59' if end_of_day else '00:00:00'}Z"
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class BhoonidhiAuth:
    """Manages Bhoonidhi JWT authentication and token caching."""

    def __init__(self, settings: Optional[Settings] = None, cache_path: Optional[Path] = None):
        self.settings = settings or get_settings()
        self.cache_path = external_path(cache_path or self.settings.data_root / "cache" / "bhoonidhi_token.json")

    def _read_cache(self) -> Optional[Dict[str, Any]]:
        try:
            if not self.cache_path.exists():
                return None
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return None

    def _write_cache(self, record: Dict[str, Any]) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix="bhoonidhi-tok-", dir=self.cache_path.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, self.cache_path)
            try:
                self.cache_path.chmod(0o600)
            except OSError:
                pass
        finally:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass

    def get_access_token(self, force_refresh: bool = False) -> str:
        """Obtain a valid access token using cached tokens, refresh token, or login."""
        now = time.time()
        cached = self._read_cache()

        # Check if cached access token is still fresh
        if cached and not force_refresh:
            token = cached.get("access_token")
            expires_at = float(cached.get("expires_at", 0))
            if token and expires_at > now + TOKEN_EXPIRY_SKEW_SECONDS:
                return str(token)

        # Try refresh token if available
        refresh_token = cached.get("refresh_token") if cached else None
        if refresh_token:
            try:
                return self._refresh_token(str(refresh_token))
            except BhoonidhiHTTPError as exc:
                if exc.status_code not in {400, 401}:
                    raise
                logger.debug("Token refresh failed; falling back to password login.")

        # Perform password login
        if not self.settings.has_bhoonidhi_credentials():
            raise BhoonidhiAuthError(
                "Bhoonidhi credentials missing. Set BHOONIDHI_USERNAME and "
                "BHOONIDHI_PASSWORD in your .env file."
            )

        return self._login()

    def _login(self) -> str:
        payload = {
            "userId": self.settings.bhoonidhi_username,
            "password": self.settings.bhoonidhi_password,
            "grant_type": "password",
        }
        res = self._post_json(TOKEN_URL, payload=payload)
        return self._store_token_response(res)

    def _refresh_token(self, refresh_token: str) -> str:
        payload = {
            "userId": self.settings.bhoonidhi_username,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        res = self._post_json(TOKEN_URL, payload=payload)
        return self._store_token_response(res, fallback_refresh_token=refresh_token)

    def _store_token_response(
        self, response: Dict[str, Any], fallback_refresh_token: Optional[str] = None
    ) -> str:
        data = response
        if "data" in response and isinstance(response["data"], dict):
            data = response["data"]
        elif "result" in response and isinstance(response["result"], dict):
            data = response["result"]

        access_token = data.get("access_token") or data.get("accessToken") or data.get("token")
        if not access_token:
            raise BhoonidhiAuthError("No access token found in auth response.")

        refresh_token = data.get("refresh_token") or data.get("refreshToken") or fallback_refresh_token
        expires_in = data.get("expires_in") or data.get("expiresIn")
        try:
            expires = max(int(float(expires_in)), 60) if expires_in is not None else 1200
        except (TypeError, ValueError):
            expires = 1200

        now = time.time()
        record = {
            "schema_version": 1,
            "access_token": str(access_token),
            "refresh_token": str(refresh_token) if refresh_token else None,
            "expires_at": now + expires,
        }
        self._write_cache(record)
        return str(access_token)

    def _post_json(self, url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        req = Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=DEFAULT_TIMEOUT) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8"))
        except HTTPError as exc:
            raise BhoonidhiHTTPError(exc.code, f"Authentication failed: HTTP {exc.code}") from None
        except (URLError, OSError, ValueError):
            raise BhoonidhiError("Authentication network/response error") from None


class BhoonidhiClient:
    """Client for querying the Bhoonidhi STAC catalogue."""

    def __init__(self, auth: Optional[BhoonidhiAuth] = None):
        self.auth = auth or BhoonidhiAuth()
        self._last_request_time: float = 0.0

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_time
        if elapsed < SEARCH_INTERVAL_SECONDS:
            time.sleep(SEARCH_INTERVAL_SECONDS - elapsed)
        self._last_request_time = time.monotonic()

    def _authenticated_request(
        self,
        url: str,
        method: str = "GET",
        payload: Optional[Dict[str, Any]] = None,
        attempts: int = DEFAULT_ATTEMPTS,
    ) -> Dict[str, Any]:
        if urlsplit(url).scheme != "https" or urlsplit(url).netloc != urlsplit(API_ROOT).netloc:
            raise BhoonidhiError("Catalogue pagination must stay on the official API origin")
        token = self.auth.get_access_token()
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        delay = 1.0

        for attempt in range(attempts):
            self._throttle()
            headers = {
                "Accept": "application/json",
                "Authorization": f"Bearer {token}",
            }
            if body is not None:
                headers["Content-Type"] = "application/json"

            req = Request(url, data=body, headers=headers, method=method)
            try:
                with urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
                    raw = resp.read()
                    return json.loads(raw.decode("utf-8"))
            except HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    # Token might have been revoked; force refresh and retry
                    token = self.auth.get_access_token(force_refresh=True)
                    continue
                if exc.code in {408, 429, 500, 502, 503, 504} and attempt + 1 < attempts:
                    retry_header = exc.headers.get("Retry-After") if exc.headers else None
                    wait_time = retry_delay(retry_header, delay)
                    time.sleep(wait_time)
                    delay = min(delay * 2.0, MAX_RETRY_DELAY_SECONDS)
                    continue
                raise BhoonidhiHTTPError(
                    exc.code, f"Request failed: HTTP {exc.code}"
                ) from None
            except (URLError, TimeoutError, OSError) as exc:
                if attempt + 1 < attempts:
                    time.sleep(delay)
                    delay = min(delay * 2.0, MAX_RETRY_DELAY_SECONDS)
                    continue
                raise BhoonidhiError(
                    f"Catalogue network error after {attempts} attempts"
                ) from None

        raise BhoonidhiError("Retry loop exceeded unexpectedly.")

    def list_collections(self) -> List[Dict[str, Any]]:
        """List all available collections on Bhoonidhi."""
        res = self._authenticated_request(COLLECTIONS_URL, method="GET")
        if isinstance(res, dict) and "collections" in res:
            return res["collections"]
        if isinstance(res, list):
            return res
        return []

    def search_page(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a single STAC search request."""
        return self._authenticated_request(SEARCH_URL, method="POST", payload=payload)

    def download_product(
        self,
        product_id: str,
        collection: str,
        destination: Path,
        attempts: int = DEFAULT_ATTEMPTS,
        max_bytes: int = 4 * 1024**3,
    ) -> Dict[str, Any]:
        """Stream, hash and CRC-check one product, publishing without overwrite."""
        for identifier in (product_id, collection):
            if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", identifier):
                raise ValueError("Invalid product or collection identifier")
        if not 1 <= attempts <= 5 or max_bytes <= 0:
            raise ValueError("Invalid download attempt/byte budget")
        destination = external_path(Path(destination))
        if destination.exists():
            raise FileExistsError("Archive already exists; verify it rather than overwriting")
        destination.parent.mkdir(parents=True, exist_ok=True)
        query = urlencode({"id": product_id, "collection": collection})
        url = f"{DOWNLOAD_URL}?{query}"
        delay = 1.0

        for attempt in range(attempts):
            partial = None
            token = self.auth.get_access_token()
            request = Request(
                url,
                headers={
                    "Accept": "application/octet-stream, application/zip",
                    "Authorization": f"Bearer {token}",
                },
                method="GET",
            )
            try:
                with urlopen(request, timeout=max(DEFAULT_TIMEOUT, 120)) as response:
                    content_type = str(response.headers.get("Content-Type") or "").lower()
                    if "json" in content_type or "text/html" in content_type:
                        raise BhoonidhiError(
                            "Download endpoint returned metadata/error content instead of an archive"
                        )
                    raw_size = response.headers.get("Content-Length")
                    expected_size = int(raw_size) if raw_size and raw_size.isdigit() else None
                    if expected_size is not None and expected_size > max_bytes:
                        raise BhoonidhiError("Product exceeds the per-archive byte budget")
                    if shutil.disk_usage(destination.parent).free < (expected_size or max_bytes) + 1024**3:
                        raise BhoonidhiError("Insufficient free storage for the bounded download")
                    hasher = hashlib.sha256()
                    total_bytes = 0
                    started = time.monotonic()
                    fd, temporary = tempfile.mkstemp(prefix=".download-", suffix=".part", dir=destination.parent)
                    partial = Path(temporary)
                    with os.fdopen(fd, "wb") as output:
                        while True:
                            chunk = response.read(DOWNLOAD_CHUNK_SIZE)
                            if not chunk:
                                break
                            total_bytes += len(chunk)
                            if total_bytes > max_bytes or time.monotonic() - started > 1800:
                                raise BhoonidhiError("Archive exceeded byte/time budget")
                            output.write(chunk)
                            hasher.update(chunk)
                        output.flush()
                        os.fsync(output.fileno())
                    if expected_size is not None and total_bytes != expected_size:
                        raise BhoonidhiError("Archive size does not match Content-Length")
                    try:
                        with zipfile.ZipFile(partial) as archive:
                            if not archive.infolist() or archive.testzip() is not None:
                                raise BhoonidhiError("Archive CRC validation failed")
                    except zipfile.BadZipFile:
                        raise BhoonidhiError("Download is not a valid ZIP archive") from None
                    # link() is atomic and refuses an existing destination, unlike replace().
                    os.link(partial, destination)
                    return {
                        "product_id": product_id,
                        "collection": collection,
                        "destination": str(destination),
                        "size_bytes": total_bytes,
                        "sha256": hasher.hexdigest(),
                        "integrity_ok": True,
                        "checksum_source": "local_stream_sha256_not_provider_checksum",
                        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
                    }
            except HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    self.auth.get_access_token(force_refresh=True)
                    continue
                if exc.code in {412, 429, 500, 502, 503, 504} and attempt + 1 < attempts:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    time.sleep(retry_delay(retry_after, delay))
                    delay = min(delay * 2.0, MAX_RETRY_DELAY_SECONDS)
                    continue
                raise BhoonidhiHTTPError(
                    exc.code,
                    f"Product download failed for {product_id}: HTTP {exc.code}",
                ) from None
            except FileExistsError:
                raise
            except (URLError, TimeoutError, IncompleteRead, ConnectionError):
                if attempt + 1 < attempts:
                    time.sleep(delay)
                    delay = min(delay * 2.0, MAX_RETRY_DELAY_SECONDS)
                    continue
                raise BhoonidhiError(
                    f"Product download network error after {attempts} attempts"
                ) from None
            finally:
                if partial is not None:
                    partial.unlink(missing_ok=True)

        raise BhoonidhiError("Product download retry loop exceeded unexpectedly")

    def search_bounded(
        self,
        payload: Dict[str, Any],
        max_pages: int = 50,
    ) -> Dict[str, Any]:
        """Search STAC catalogue following pagination up to max_pages."""
        if max_pages < 1:
            raise ValueError("max_pages must be positive")
        features: List[Dict[str, Any]] = []
        links: List[Dict[str, Any]] = []
        page_counts: List[int] = []
        current_payload: Optional[Dict[str, Any]] = dict(payload)
        current_url = SEARCH_URL
        current_method = "POST"
        pages = 0
        next_link_seen = False

        while pages < max_pages:
            # A 404 is an API/error response, not evidence of an empty
            # catalogue. Empty searches should be returned as a normal STAC
            # FeatureCollection by the service.
            res = self._authenticated_request(
                current_url,
                method=current_method,
                payload=current_payload,
            )
            if not isinstance(res, dict) or not isinstance(res.get("features"), list):
                raise BhoonidhiError("Search did not return a STAC feature list; not an empty result")
            page_feats = res.get("features", [])
            features.extend(page_feats)
            page_links = res.get("links", [])
            links.extend(page_links)
            page_counts.append(len(page_feats))
            pages += 1

            # Find next page link
            next_link = None
            for l in page_links:
                if isinstance(l, dict) and l.get("rel") == "next":
                    next_link = l
                    break

            next_link_seen = bool(next_link and next_link.get("href"))
            if not next_link_seen:
                break

            href = next_link["href"]
            current_url = urljoin(f"{API_ROOT}/", href)
            current_method = str(next_link.get("method", "GET")).upper()
            if current_method not in {"GET", "POST"}:
                raise BhoonidhiError("Unsupported pagination method")
            if current_method == "POST":
                body = next_link.get("body") or {}
                current_payload = {**(current_payload or payload), **body} if next_link.get("merge") else body
            else:
                current_payload = None

        return {
            "type": "FeatureCollection",
            "features": features,
            "links": links,
            "audit": {
                "pages_fetched": pages,
                "page_feature_counts": page_counts,
                "total_features": len(features),
                "pagination_capped": pages >= max_pages and next_link_seen,
                "complete": not next_link_seen,
                "queried_at": datetime.now(timezone.utc).isoformat(),
            },
        }


    def search_collection(
        self,
        collections: List[str],
        bbox: List[float],
        start_date: str,
        end_date: str,
        max_pages: int = 50,
        limit: int = 500,
        online_only: bool = False,
    ) -> Dict[str, Any]:
        """Search with bounded date chunking and optional ``Online = Y``.

        Bhoonidhi documents a maximum search ``limit`` of 500 and a search
        rate limit of three requests per second. The client therefore caps the
        requested page size, follows STAC pagination only up to ``max_pages``,
        and spaces requests through :meth:`_throttle`.
        """
        dt_start = _parse_query_datetime(start_date)
        dt_end = _parse_query_datetime(end_date, end_of_day=True)
        if dt_end < dt_start:
            raise ValueError(f"end_date precedes start_date: {start_date} > {end_date}")

        safe_limit = max(1, min(int(limit), 500))

        all_features_by_id: Dict[str, Dict[str, Any]] = {}
        chunks: List[Dict[str, Any]] = []
        cursor = dt_start

        while cursor <= dt_end:
            chunk_end = min(
                dt_end,
                cursor + timedelta(days=MAX_API_DATE_RANGE_DAYS) - timedelta(seconds=1),
            )
            chunk_iso = (
                f"{cursor.strftime('%Y-%m-%dT%H:%M:%SZ')}/{chunk_end.strftime('%Y-%m-%dT%H:%M:%SZ')}"
            )
            payload: Dict[str, Any] = {
                "collections": collections,
                "bbox": bbox,
                "datetime": chunk_iso,
                "limit": safe_limit,
            }
            if online_only:
                payload.update(
                    {
                        "filter": {
                            "args": [{"property": "Online"}, "Y"],
                            "op": "eq",
                        },
                        "filter-lang": "cql2-json",
                    }
                )
            logger.info("Querying Bhoonidhi chunk: %s for %s", chunk_iso, collections)
            res = self.search_bounded(payload, max_pages=max_pages)
            chunk_features = res.get("features", [])
            for feat in chunk_features:
                fid = feat.get("id") or str(feat)
                all_features_by_id[fid] = feat
            chunks.append(
                {
                    "datetime": chunk_iso,
                    "collections": list(collections),
                    "online_only": online_only,
                    "limit": safe_limit,
                    "pages_fetched": res.get("audit", {}).get("pages_fetched"),
                    "page_feature_counts": res.get("audit", {}).get("page_feature_counts", []),
                    "features_returned": len(chunk_features),
                    "pagination_capped": res.get("audit", {}).get("pagination_capped", False),
                }
            )
            cursor = chunk_end + timedelta(seconds=1)

        return {
            "type": "FeatureCollection",
            "features": list(all_features_by_id.values()),
            "audit": {
                "collections": collections,
                "bbox": bbox,
                "date_range": f"{start_date}/{end_date}",
                "online_only": online_only,
                "limit": safe_limit,
                "max_pages": max_pages,
                "complete": all(not chunk["pagination_capped"] for chunk in chunks),
                "chunks": chunks,
                "total_unique_features": len(all_features_by_id),
                "queried_at": datetime.now(timezone.utc).isoformat(),
            },
        }


def parse_cloud_status(properties: Dict[str, Any]) -> Tuple[str, Optional[float]]:
    """Return only an explicitly categorical cloud status.

    Numeric catalogue fields are retained by the audit as raw properties, but
    they are not converted to percentages or threshold-labelled. Bhoonidhi
    responses do not establish whether those fields are fractions, percentages,
    estimates, or quality flags. A status is therefore known only when an
    explicit categorical value is supplied.
    """
    for key in ("cloud_status", "cloud_state", "cloud_condition"):
        value = properties.get(key)
        if not isinstance(value, str):
            continue
        normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
        if normalized in {"clear", "cloudy", "partly_cloudy"}:
            return normalized, None
    return "unknown", None


def analyze_catalogue_features(
    optical_features: List[Dict[str, Any]],
    sar_features: List[Dict[str, Any]],
    max_optical_sar_gap_days: int = 15,
) -> Dict[str, Any]:
    """Perform data audit, cloud check, and temporal pair matching.
    
    Adheres strictly to research guidelines:
    - Reports online/offline counts
    - Identifies cloud cover status explicitly
    - Finds optical-SAR candidate pairs by acquisition timestamp
    """
    optical_summary = []
    for f in optical_features:
        props = f.get("properties", {})
        cloud_label, cloud_pct = parse_cloud_status(props)
        optical_summary.append({
            "id": f.get("id"),
            "datetime": props.get("datetime") or props.get("Imaging_Date"),
            "online": props.get("Online") == "Y",
            "cloud_status": cloud_label,
            "cloud_percent": cloud_pct,
            "platform": props.get("Platform", "ResourceSat-2A"),
            "bbox": f.get("bbox"),
        })

    sar_summary = []
    for f in sar_features:
        props = f.get("properties", {})
        sar_summary.append({
            "id": f.get("id"),
            "datetime": props.get("datetime") or props.get("Imaging_Date"),
            "online": props.get("Online") == "Y",
            "polarisation": props.get("polarisation") or props.get("Polarisation"),
            "bbox": f.get("bbox"),
        })

    # Pair matching
    candidate_pairs = []
    for opt in optical_summary:
        opt_dt_str = opt["datetime"]
        if not opt_dt_str:
            continue
        try:
            opt_dt = datetime.fromisoformat(opt_dt_str.replace("Z", "+00:00").split(" ")[0])
        except Exception:
            continue

        for sar in sar_summary:
            sar_dt_str = sar["datetime"]
            if not sar_dt_str:
                continue
            try:
                sar_dt = datetime.fromisoformat(sar_dt_str.replace("Z", "+00:00").split(" ")[0])
            except Exception:
                continue

            gap_days = abs((sar_dt - opt_dt).days)
            if gap_days <= max_optical_sar_gap_days:
                candidate_pairs.append({
                    "optical_id": opt["id"],
                    "optical_datetime": opt_dt_str,
                    "optical_cloud_status": opt["cloud_status"],
                    "sar_id": sar["id"],
                    "sar_datetime": sar_dt_str,
                    "temporal_gap_days": gap_days,
                })

    return {
        "optical_total": len(optical_summary),
        "optical_online": sum(1 for o in optical_summary if o["online"]),
        "optical_cloud_status_breakdown": {
            "known": sum(1 for o in optical_summary if o["cloud_status"] != "unknown"),
            "unknown": sum(1 for o in optical_summary if o["cloud_status"] == "unknown"),
        },
        "sar_total": len(sar_summary),
        "sar_online": sum(1 for s in sar_summary if s["online"]),
        "candidate_pairs_found": len(candidate_pairs),
        "candidate_pairs": candidate_pairs,
        "optical_features": optical_summary,
        "sar_features": sar_summary,
    }
