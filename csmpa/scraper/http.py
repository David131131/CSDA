"""Polite HTTP client for HLTV.

HLTV sits behind Cloudflare, so a plain `requests` call is usually refused.
`curl_cffi` impersonates a real Chrome TLS fingerprint, which is normally
enough from a home or campus connection. Every page is cached on disk so a
re-run never re-downloads a finished match, and requests are spaced out to
keep the load on HLTV low.
"""

from __future__ import annotations

import gzip
import hashlib
import logging
import random
import time
from pathlib import Path

log = logging.getLogger(__name__)

BASE_URL = "https://www.hltv.org"


class BlockedError(RuntimeError):
    """Raised when HLTV/Cloudflare serves a challenge instead of the page."""


class HltvClient:
    def __init__(
        self,
        cache_dir: str | Path = "data/cache",
        min_delay: float = 3.0,
        max_delay: float = 6.0,
        impersonate: str = "chrome",
    ) -> None:
        from curl_cffi import requests as cffi_requests

        self.session = cffi_requests.Session(impersonate=impersonate)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_delay = min_delay
        self.max_delay = max_delay
        self._last_request = 0.0

    def _cache_path(self, path: str) -> Path:
        digest = hashlib.sha1(path.encode()).hexdigest()
        return self.cache_dir / digest[:2] / f"{digest}.html.gz"

    def get(self, path: str, use_cache: bool = True, retries: int = 3) -> str:
        """Fetch `path` (e.g. "/results?event=8038"), using the disk cache if allowed."""
        cache_file = self._cache_path(path)
        if use_cache and cache_file.exists():
            return gzip.decompress(cache_file.read_bytes()).decode("utf-8")

        for attempt in range(1, retries + 1):
            wait = self._last_request + random.uniform(self.min_delay, self.max_delay) - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.time()
            log.info("GET %s", path)
            resp = self.session.get(BASE_URL + path, timeout=30)
            text = resp.text
            if resp.status_code == 200 and not _looks_like_challenge(text):
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(gzip.compress(text.encode("utf-8")))
                return text
            log.warning("HTTP %s on %s (attempt %d/%d)", resp.status_code, path, attempt, retries)
            if resp.status_code == 404:
                raise FileNotFoundError(path)
            time.sleep(15 * attempt)
        raise BlockedError(f"Could not fetch {path}: HLTV/Cloudflare refused the request")


def _looks_like_challenge(html: str) -> bool:
    head = html[:5000]
    return "Just a moment..." in head or "cf-challenge" in head or "challenge-platform" in head
