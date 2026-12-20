"""Claude Code (subscription) provider: runs the official, locally installed `claude` CLI in headless mode.

    claude -p --output-format json --model <alias> --tools "" --no-session-persistence --strict-mcp-config --system-prompt <s>

- Local login: the CLI uses the login of the user who runs the API server (Claude Pro/Max subscription).
- Headless/Docker: the owner runs `claude setup-token` on their own machine and stores the long-lived token in
  /settings/ai (encrypted). It is passed only as the environment variable CLAUDE_CODE_OAUTH_TOKEN to the CLI
  subprocess: never logged, never returned to the browser, never used for direct HTTP calls.
- No credential files are read; no tokens are extracted. Tools are disabled (`--tools ""`), MCP servers are not loaded,
  sessions are not persisted, and the CLI runs in an empty temporary directory.
- Enabled only when OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE=1 (self-hosted instance). A subscription is personal: on a shared
  instance every user stores their own token, which is used only for their own requests.
Install: Anthropic's native installer, `curl -fsSL https://claude.ai/install.sh | bash` (then `claude` must be on PATH of the API
process; the Docker image docker/api.Dockerfile ships it, pinned).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

from app.core.config import _get
from app.i18n import pick, tl

MODELS = [{"id": "opus", "label": ("Opus (latest, via Claude Code)", "Opus (neueste, über Claude Code)")},
          {"id": "sonnet", "label": ("Sonnet (latest)", "Sonnet (neueste)")}, {"id": "haiku", "label": ("Haiku (latest)", "Haiku (neueste)")}]


def models() -> list[dict]:
    """The model aliases with their labels in the request's language."""
    return [{**m, "label": pick(m["label"])} for m in MODELS]
INSTALL_HINT = "curl -fsSL https://claude.ai/install.sh | bash"
NOTICE = (("A Claude subscription is personal. Use this provider only on an instance you run for yourself. On a shared "
           "instance each user stores their own token in their account; it is never shared with other users."),
          ("Ein Claude-Abonnement ist persönlich. Diesen Anbieter nur auf einer selbst betriebenen Instanz verwenden. Auf einer "
           "gemeinsam genutzten Instanz hinterlegt jeder Nutzer seinen eigenen Token in seinem Konto; er wird nie mit anderen "
           "Nutzern geteilt."))      # (English, German)
TIMEOUT = 900


def allowed() -> bool:
    return _get("OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE") in ("1", "true", "yes")


def detect() -> dict:
    path = shutil.which("claude")
    out = {"allowed": allowed(), "found": bool(path), "path": path, "version": None, "install_hint": INSTALL_HINT,
           "notice": pick(NOTICE), "models": models()}
    if path:
        try:
            r = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=30)
            out["version"] = (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr) else None
        except (OSError, subprocess.TimeoutExpired):
            out["version"] = None
    return out


def _flatten(system: str | None, messages: list[dict]) -> str:
    parts = []
    for m in messages:
        c = m["content"] if isinstance(m["content"], str) else "\n".join(b.get("text", "") for b in m["content"] if isinstance(b, dict))
        parts.append(c if m["role"] == "user" else f"(previous answer)\n{c}")
    return "\n\n".join(parts)


SECRET = re.compile(r"sk-ant-[\w-]+")
LIMIT = re.compile(r"(usage limit|limit reached|hit your limit|rate limit)", re.I)


def parse_limit(text: str) -> tuple[bool, str | None]:
    """Recognise subscription-limit messages; returns (is_limit, resets_at ISO or None)."""
    if not text or not LIMIT.search(text):
        return False, None
    m = re.search(r"\|(\d{10})", text)
    if m:
        return True, datetime.fromtimestamp(int(m.group(1)), tz=timezone.utc).isoformat()
    m = re.search(r"resets?\s+(?:at\s+)?([^\n.·]+)", text, re.I)
    return True, (m.group(1).strip() if m else None)


def run(token: str | None, model: str, system: str | None, messages: list[dict]):
    from app.ai import AIResult, AIUnavailable

    if not allowed():
        raise AIUnavailable("not_allowed", tl("The Claude Code provider is disabled on this instance (OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE).",
                                             "Der Anbieter Claude Code ist auf dieser Instanz ausgeschaltet (OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE)."))
    path = shutil.which("claude")
    if not path:
        raise AIUnavailable("not_installed", tl(f"The `claude` CLI is not installed on the server ({INSTALL_HINT}).",
                                               f"Die `claude`-CLI ist auf dem Server nicht installiert ({INSTALL_HINT})."))
    cmd = [path, "-p", "--output-format", "json", "--tools", "", "--no-session-persistence", "--strict-mcp-config"]
    if model:
        cmd += ["--model", model]
    if system:
        cmd += ["--system-prompt", system]
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")}
    token = re.sub(r"\s+", "", token or "")   # the terminal wraps the long token: a copied line break or space breaks it
    if token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    with tempfile.TemporaryDirectory(prefix="of-claude-") as cwd:
        try:
            r = subprocess.run(cmd, input=_flatten(None, messages), capture_output=True, text=True, timeout=TIMEOUT, cwd=cwd, env=env)
        except subprocess.TimeoutExpired as e:
            raise AIUnavailable("timeout", tl("Claude Code did not answer in time.", "Claude Code hat nicht rechtzeitig geantwortet.")) from e
        except OSError as e:
            raise AIUnavailable("unreachable", tl("The `claude` CLI could not be started.", "Die `claude`-CLI ließ sich nicht starten.")) from e
    raw = (r.stdout or "").strip()
    try:
        data = json.loads(raw.splitlines()[-1]) if raw else {}
    except ValueError:
        data = {}
    text = data.get("result") if isinstance(data, dict) else None
    err_text = text if (data.get("is_error") or r.returncode) else ""
    if r.returncode or data.get("is_error"):
        blob = f"{err_text or ''}\n{(r.stderr or '')[-500:]}"
        # why it failed, for the log: the CLI's own words, never a token (anything shaped like one is blanked)
        print("claude_code failed: " + SECRET.sub("[token]", f"rc={r.returncode} api_error={data.get('api_error')} status={data.get('api_error_status')} "
              f"token={'yes' if token else 'no'} len={len(token)} text={str(err_text or '')[:200]!r} stderr={(r.stderr or '')[-300:]!r} stdout={'' if data else raw[-200:]!r}"), flush=True)
        is_limit, resets = parse_limit(blob)
        if is_limit:
            e = AIUnavailable("usage_limit", tl(f"Claude subscription usage limit reached{', resets at ' + resets if resets else ''}.",
                                                f"Nutzungslimit des Claude-Abonnements erreicht{', zurückgesetzt um ' + resets if resets else ''}."))
            e.resets_at = resets  # type: ignore[attr-defined]
            raise e
        if data.get("api_error") == "no_credential" or (not token and re.search(r"not logged in", blob, re.I)):
            raise AIUnavailable("auth", tl("Claude Code has no token: paste the token from `claude setup-token` under Settings → AI.",
                                       "Claude Code hat keinen Token: den Token aus `claude setup-token` unter Einstellungen → KI einfügen."))
        if data.get("api_error_status") == 401 or re.search(r"(authenticat|token|unauthori)", blob, re.I):
            raise AIUnavailable("auth", tl("The Claude Code token was refused (401): it is invalid, expired or was copied incompletely. "
                                           "Run `claude setup-token` again and paste the whole token, without line breaks.",
                                           "Der Claude-Code-Token wurde abgelehnt (401): Er ist ungültig, abgelaufen oder unvollständig kopiert. "
                                           "`claude setup-token` erneut ausführen und den ganzen Token ohne Zeilenumbrüche einfügen."))
        raise AIUnavailable("provider_error", tl("Claude Code returned an error.", "Claude Code hat einen Fehler gemeldet."))
    usage = data.get("usage") or {}
    return AIResult(text=text or "", provider="claude_code", model=data.get("model") or model or "claude-code",
                    input_tokens=int(usage.get("input_tokens") or 0) + int(usage.get("cache_read_input_tokens") or 0),
                    output_tokens=int(usage.get("output_tokens") or 0), stop_reason=data.get("subtype"),
                    meta={"cost_usd_equivalent": data.get("total_cost_usd")})
