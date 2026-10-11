"""Bhoonidhi STAC API client and audit utilities.

Safe authentication with token caching, rate-limited bounded STAC searches,
and metadata-only catalogue auditing. Never logs or leaks credentials.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urljoin, urlparse
from urllib.request import Request, urlopen

from cloudremoval.settings import Settings, get_settings

logger = logging.getLogger(__name__)

API_ROOT = "https://bhoonidhi-api.nrsc.gov.in"
TOKEN_URL = f"{API_ROOT}/auth/token"
SEARCH_URL = f"{API_ROOT}/data/search"
COLLECTIONS_URL = f"{API_ROOT}/data/collections"

DEFAULT_TIMEOUT = 30
DEFAULT_ATTEMPTS = 5
TOKEN_EXPIRY_SKEW_SECONDS = 90
MAX_RETRY_DELAY_SECONDS = 60.0
SEARCH_INTERVAL_SECONDS = 0.35  # ~3 requests/second max
MAX_API_DATE_RANGE_DAYS = 365

# Known Collections
COLLECTION_LISS4_RS2A = "ResourceSat-2A_LISS4-MX70_L2"
COLLECTION_LISS4_RS2 = "ResourceSat-2_LISS4-MX70_L2"
COLLECTION_SAR_EOS04 = "EOS-04_SAR-MRS_L2B"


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


def _redact(text: str, secrets: Optional[List[str]] = None) -> str:
    """Strip secret values from error strings."""
    result = str(text)
    if secrets:
        for s in secrets:
            if s and len(s) >= 3:
                result = result.replace(s, "<redacted>")
    return result


def _jwt_expiry(token: str) -> Optional[float]:
    """Extract expiry from JWT payload without verification."""
    if not token:
        return None
    pieces = token.split(".")
    if len(pieces) != 3:
        return None
    try:
        padded = pieces[1] + "=" * (-len(pieces[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        exp = payload.get("exp")
        return float(exp) if exp is not None else None
    except Exception:
        return None


class BhoonidhiAuth:
    """Manages Bhoonidhi JWT authentication and token caching."""

    def __init__(self, settings: Optional[Settings] = None, cache_path: Optional[Path] = None):
        self.settings = settings or get_settings()
        self.cache_path = cache_path or (
            Path.home() / ".cache" / "cloudremoval" / "bhoonidhi_token.json"
        )
        self._secrets = [
            s for s in [self.settings.bhoonidhi_password, self.settings.bhoonidhi_username] if s
        ]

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
            except Exception:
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
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
            "userId": self.settings.bhoonidhi_username,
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
            "user_id": self.settings.bhoonidhi_username,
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
            msg = f"HTTP {exc.code}"
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
                msg += f": {_redact(detail, self._secrets)}"
            except Exception:
                pass
            raise BhoonidhiHTTPError(exc.code, msg) from exc
        except Exception as exc:
            raise BhoonidhiError(f"Network error: {_redact(str(exc), self._secrets)}") from exc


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
                if exc.code == 404:
                    # Live API returns 404 when no results match
                    return {"type": "FeatureCollection", "features": [], "links": []}
                if exc.code in {408, 429, 500, 502, 503, 504} and attempt + 1 < attempts:
                    retry_header = exc.headers.get("Retry-After") if exc.headers else None
                    wait_time = float(retry_header) if retry_header else delay
                    time.sleep(wait_time)
                    delay = min(delay * 2.0, MAX_RETRY_DELAY_SECONDS)
                    continue
                raise BhoonidhiHTTPError(exc.code, f"Request failed: HTTP {exc.code}") from exc
            except (URLError, TimeoutError, OSError) as exc:
                if attempt + 1 < attempts:
                    time.sleep(delay)
                    delay = min(delay * 2.0, MAX_RETRY_DELAY_SECONDS)
                    continue
                raise BhoonidhiError(f"Network error after {attempts} attempts: {exc}") from exc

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

    def search_bounded(
        self,
        payload: Dict[str, Any],
        max_pages: int = 50,
    ) -> Dict[str, Any]:
        """Search STAC catalogue following pagination up to max_pages."""
        features: List[Dict[str, Any]] = []
        links: List[Dict[str, Any]] = []
        current_payload: Optional[Dict[str, Any]] = dict(payload)
        current_url = SEARCH_URL
        current_method = "POST"
        pages = 0

        while pages < max_pages:
            res = self._authenticated_request(
                current_url, method=current_method, payload=current_payload
            )
            page_feats = res.get("features", [])
            features.extend(page_feats)
            page_links = res.get("links", [])
            links.extend(page_links)
            pages += 1

            # Find next page link
            next_link = None
            for l in page_links:
                if isinstance(l, dict) and l.get("rel") == "next":
                    next_link = l
                    break

            if not next_link or not next_link.get("href"):
                break

            href = next_link["href"]
            current_url = urljoin(f"{API_ROOT}/", href)
            current_method = str(next_link.get("method", "GET")).upper()
            current_payload = next_link.get("body") if current_method == "POST" else None

        return {
            "type": "FeatureCollection",
            "features": features,
            "links": links,
            "audit": {
                "pages_fetched": pages,
                "total_features": len(features),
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
    ) -> Dict[str, Any]:
        """Search with automatic date chunking (max 365 days per chunk)."""
        dt_start = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
        dt_end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
        if dt_start.tzinfo is None:
            dt_start = dt_start.replace(tzinfo=timezone.utc)
        if dt_end.tzinfo is None:
            dt_end = dt_end.replace(tzinfo=timezone.utc)

        all_features_by_id: Dict[str, Dict[str, Any]] = {}
        cursor = dt_start

        while cursor <= dt_end:
            chunk_end = min(dt_end, cursor + timedelta(days=MAX_API_DATE_RANGE_DAYS - 1))
            chunk_iso = (
                f"{cursor.strftime('%Y-%m-%dT%H:%M:%SZ')}/{chunk_end.strftime('%Y-%m-%dT%H:%M:%SZ')}"
            )
            payload = {
                "collections": collections,
                "bbox": bbox,
                "datetime": chunk_iso,
            }
            logger.info("Querying Bhoonidhi chunk: %s for %s", chunk_iso, collections)
            res = self.search_bounded(payload, max_pages=max_pages)
            for feat in res.get("features", []):
                fid = feat.get("id") or str(feat)
                all_features_by_id[fid] = feat
            cursor = chunk_end + timedelta(days=1)

        return {
            "type": "FeatureCollection",
            "features": list(all_features_by_id.values()),
            "audit": {
                "collections": collections,
                "bbox": bbox,
                "date_range": f"{start_date}/{end_date}",
                "total_unique_features": len(all_features_by_id),
                "queried_at": datetime.now(timezone.utc).isoformat(),
            },
        }


def parse_cloud_status(properties: Dict[str, Any]) -> Tuple[str, Optional[float]]:
    """Determine cloud cover status from feature properties.
    
    Returns (status_label, cloud_percentage_if_known).
    Per rules: Never label unknown cloud status as cloudy or clear.
    """
    for key in ("cloud_cover", "cloud_coverage", "cloud_fraction", "CloudCover"):
        val = properties.get(key)
        if val is not None and val != "-NA-":
            try:
                num = float(val)
                label = "clear" if num < 10.0 else ("cloudy" if num > 30.0 else "partly_cloudy")
                return label, num
            except ValueError:
                pass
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
