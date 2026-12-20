"""Runtime settings from environment variables (and the project .env for local runs).

Every setting has a safe default for local development. Production sets OPENCOMPANYFACTS_ENV=production,
an explicit CORS_ORIGINS list, ADMIN_TOKEN, API_KEY_PEPPER and RATE_LIMIT_TRUSTED_IPS="" (nobody exempt).
Secrets are never logged.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def _dotenv() -> dict[str, str]:
    env = ROOT / ".env"
    out: dict[str, str] = {}
    try:
        for line in env.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


LEGACY_PREFIX = "OPEN" + "FILINGS_"  # prefix of the project's former name, still read as a fallback (deprecated)
NEW_PREFIX = "OPENCOMPANYFACTS_"


def _get(name: str, default: str = "") -> str:
    v = os.environ.get(name) or _dotenv().get(name)
    if not v and name.startswith(NEW_PREFIX):  # deprecated fallback: the variable under the former name
        old = LEGACY_PREFIX + name[len(NEW_PREFIX):]
        v = os.environ.get(old) or _dotenv().get(old)
    return v or default


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in _get(name, default).split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    env: str = "development"
    version: str = "1.4.0"
    admin_token: str = ""
    api_key_pepper: str = ""
    cors_origins: list[str] = field(default_factory=list)
    cors_origin_regex: str | None = None
    # requests per minute
    rate_anon_per_min: int = 120
    rate_key_per_min: int = 1200
    rate_tier_per_min: dict[str, int] = field(default_factory=dict)
    rate_trusted_ips: list[str] = field(default_factory=list)
    log_json: bool = True
    hsts: bool = False
    metrics_public: bool = False
    # separate origin that renders original filings (app/sandbox.py); never the API or web origin
    sandbox_origin: str = "http://localhost:8766"
    sandbox_frame_ancestors: list[str] = field(default_factory=list)

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache(maxsize=1)
def settings() -> Settings:
    env = _get("OPENCOMPANYFACTS_ENV", "development")
    dev = env != "production"
    origins = _list("CORS_ORIGINS", "")
    return Settings(
        env=env,
        admin_token=_get("ADMIN_TOKEN"),
        # pepper for key hashes; falls back to the admin token in dev so hashes are not plain sha256
        api_key_pepper=_get("API_KEY_PEPPER") or _get("ADMIN_TOKEN") or "dev-pepper",
        cors_origins=origins,
        cors_origin_regex=None if origins else (r"http://(localhost|127\.0\.0\.1):\d+" if dev else None),
        rate_anon_per_min=int(_get("RATE_LIMIT_ANON_PER_MIN", "120")),
        rate_key_per_min=int(_get("RATE_LIMIT_KEY_PER_MIN", "1200")),
        rate_tier_per_min={"standard": int(_get("RATE_LIMIT_STANDARD_PER_MIN", "1200")),
                           "research": int(_get("RATE_LIMIT_RESEARCH_PER_MIN", "3000")),
                           "enterprise": int(_get("RATE_LIMIT_ENTERPRISE_PER_MIN", "6000")),
                           "internal": 0},  # 0 = unlimited
        # local web server and test runs talk to the API from localhost ("testclient" = Starlette TestClient);
        # production defaults to "" (nobody exempt) or the web pod IP
        rate_trusted_ips=_list("RATE_LIMIT_TRUSTED_IPS", "127.0.0.1,::1,testclient" if dev else ""),
        log_json=_get("LOG_JSON", "1") != "0",
        hsts=_get("HSTS", "0" if dev else "1") == "1",
        metrics_public=_get("METRICS_PUBLIC", "0") == "1",
        sandbox_origin=_get("SANDBOX_ORIGIN", "http://localhost:8766").rstrip("/"),
        # who may embed the sandbox: the web app origins (CORS_ORIGINS in production)
        sandbox_frame_ancestors=_list("SANDBOX_FRAME_ANCESTORS", ",".join(origins) or ("http://localhost:*,http://127.0.0.1:*" if dev else "")),
    )
