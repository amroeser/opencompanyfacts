"""Shared helpers for the market-data packages (holdings, insiders, dividends, calendar, macro)."""
import shutil
import sys
import time
from pathlib import Path

import httpx

from app import sec_throttle

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MIN_FREE_BYTES = 2 * 1024**3  # stop work below 2 GB free (the dev disk is small)


def sec_user_agent() -> str:
    from app.core.source_keys import get_key
    ua = get_key("SEC_USER_AGENT")  # Settings › Data sources, else env / .env
    if not ua:
        sys.exit("SEC_USER_AGENT is not set (SEC fair-access policy requires a declared contact)")
    return ua


def free_bytes(path: Path = DATA) -> int:
    path.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(path).free


def require_disk(extra: int = 0) -> None:
    if free_bytes() - extra < MIN_FREE_BYTES:
        sys.exit(f"stopping: only {free_bytes() / 1024**3:.1f} GB free (need ≥ 2 GB + {extra / 1024**3:.1f} GB)")


class SecClient:
    """≤ 5 requests/s, declared User-Agent on every request, retries on 429/5xx."""

    def __init__(self) -> None:
        self.client = httpx.Client(headers={"User-Agent": sec_user_agent()}, timeout=120, follow_redirects=True)

    def get(self, url: str, **kw) -> httpx.Response:
        for attempt in range(5):
            sec_throttle.wait()
            try:
                r = self.client.get(url, **kw)
            except httpx.TransportError:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            return r
        raise RuntimeError(f"giving up on {url}")

    def download(self, url: str, dest: Path) -> Path:
        """Stream a bulk file to disk (checks free space first, resumes nothing: small enough)."""
        sec_throttle.wait()
        head = self.client.head(url)
        size = int(head.headers.get("content-length", "0") or 0)
        require_disk(size)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and size and dest.stat().st_size == size:
            return dest
        tmp = dest.with_suffix(dest.suffix + ".part")
        sec_throttle.wait()
        with self.client.stream("GET", url) as r:
            r.raise_for_status()
            with tmp.open("wb") as fh:
                for chunk in r.iter_bytes(1 << 20):
                    fh.write(chunk)
        tmp.replace(dest)
        return dest
