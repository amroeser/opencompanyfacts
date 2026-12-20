"""Delivery: e-mail over SMTP, Slack and Discord incoming webhooks, the Telegram Bot API.

Targets are checked when a subscription is saved (check_target): Slack and Discord webhooks must be the providers'
own https addresses (hooks.slack.com, discord.com), so a subscription cannot make this server call arbitrary hosts;
DIGEST_ANY_WEBHOOK_HOST=1 allows other Slack-compatible hosts (e.g. a self-hosted Mattermost), never private, loopback,
link-local or metadata addresses (app.net_guard, on every instance). Chat messages go through net_guard's client: the
host is resolved again when sending and only a checked public address is dialled (DNS rebinding), redirects are not
followed. E-mail needs DIGEST_SMTP_HOST and _FROM; Telegram needs DIGEST_TELEGRAM_BOT_TOKEN (the subscriber first
writes to the bot, which can only message chats that did).

A chat target is confirmed like an e-mail address before any digest goes to it: a 6-digit code is posted to the chat
(code_message) and has to be entered in the API or the web app (app/routers/digests.py).

A failed send raises SendError; permanent=True (webhook deleted, bot blocked, address refused) pauses the
subscription instead of retrying.
"""
from __future__ import annotations

import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from urllib.parse import urlparse

import httpx

from app import net_guard
from app.digest.config import DigestConfig, config
from app.digest.render import Rendered

UA = "opencompanyfacts-digest/1.0"
TIMEOUT_S = 15
SLACK_HOSTS = {"hooks.slack.com"}
DISCORD_HOSTS = {"discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com"}
TELEGRAM_CHAT = re.compile(r"^(-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$")


class SendError(Exception):
    def __init__(self, message: str, permanent: bool = False):
        super().__init__(message)
        self.permanent = permanent


def check_target(channel: str, target: str, cfg: DigestConfig | None = None) -> str | None:
    """Why this target cannot be used, or None. E-mail addresses are checked by the API model (EmailStr)."""
    cfg = cfg or config()
    if channel == "email":
        return None if cfg.email_enabled else "e-mail delivery is not configured on this server (DIGEST_SMTP_HOST)"
    if channel == "telegram":
        if not cfg.telegram_enabled:
            return "Telegram delivery is not configured on this server (DIGEST_TELEGRAM_BOT_TOKEN)"
        return None if TELEGRAM_CHAT.match(target) else "Telegram target must be a numeric chat id or an @channel name"
    if channel in ("slack", "discord"):
        u = urlparse(target)
        if u.scheme != "https" or not u.hostname:
            return "webhook URL must start with https://"
        if u.username or u.password:
            return "credentials in the URL are not allowed"
        if not cfg.any_webhook_host:
            if channel == "slack" and (u.hostname not in SLACK_HOSTS or not u.path.startswith("/services/")):
                return "Slack webhook must be an https://hooks.slack.com/services/... address"
            if channel == "discord" and (u.hostname not in DISCORD_HOSTS or not u.path.startswith("/api/webhooks/")):
                return "Discord webhook must be an https://discord.com/api/webhooks/... address"
        if u.hostname in SLACK_HOSTS | DISCORD_HOSTS:
            return None  # the providers' own hosts; the address is still checked when sending (net_guard)
        return net_guard.url_problem(target, require_https=True)
    return f"unknown channel {channel!r}"


def mask(channel: str, target: str) -> str:
    """A target as shown back to the subscriber (never the full webhook secret)."""
    if channel == "email":
        name, _, domain = target.partition("@")
        return f"{name[:2]}…@{domain}" if domain else "…"
    if channel in ("slack", "discord"):
        u = urlparse(target)
        return f"{u.scheme}://{u.hostname}{u.path[:24]}…"
    return target[:3] + "…" if len(target) > 6 else target


# ───────────────────────── e-mail ─────────────────────────

def email_message(cfg: DigestConfig, to: str, subject: str, text: str, html: str | None, unsubscribe_url: str | None) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.smtp_from if "<" in cfg.smtp_from else formataddr(("Open Company Facts", cfg.smtp_from))
    msg["To"] = to
    msg["Message-ID"] = make_msgid(domain=(cfg.smtp_from.rsplit("@", 1)[-1].strip("> ") or None))
    msg["Auto-Submitted"] = "auto-generated"
    if unsubscribe_url:  # RFC 2369 + RFC 8058 one-click (the POST goes to the same URL)
        msg["List-Unsubscribe"] = f"<{unsubscribe_url}>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def send_email(msg: EmailMessage, cfg: DigestConfig | None = None, smtp_factory=None) -> None:
    cfg = cfg or config()
    if not cfg.email_enabled:
        raise SendError("e-mail delivery is not configured (DIGEST_SMTP_HOST, DIGEST_SMTP_FROM)")
    try:
        if smtp_factory is not None:
            server = smtp_factory(cfg)
        elif cfg.smtp_tls == "ssl":
            server = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT_S, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT_S)
        with server:
            if cfg.smtp_tls == "starttls" and smtp_factory is None:
                server.starttls(context=ssl.create_default_context())
            if cfg.smtp_user:
                server.login(cfg.smtp_user, cfg.smtp_password)
            server.send_message(msg)
    except smtplib.SMTPRecipientsRefused as e:
        raise SendError(f"address refused: {e}", permanent=True) from e
    except (smtplib.SMTPException, OSError) as e:
        raise SendError(f"SMTP: {e.__class__.__name__}: {e}") from e


# ───────────────────────── chat ─────────────────────────

def _post(client: httpx.Client, url: str, payload: dict, gone: tuple[int, ...] = (404, 410)) -> httpx.Response:
    try:
        r = client.post(url, json=payload, headers={"User-Agent": UA}, timeout=TIMEOUT_S, follow_redirects=False)
    except httpx.HTTPError as e:
        raise SendError(f"{e.__class__.__name__}: {e}") from e
    if r.status_code in gone:
        raise SendError(f"HTTP {r.status_code}: {r.text[:200]}", permanent=True)
    if r.status_code == 429:
        wait = float(r.headers.get("retry-after") or 0)
        if 0 < wait <= 10:  # a short rate limit between the messages of one digest: wait once
            time.sleep(wait)
            return _post(client, url, payload, gone)
    if not 200 <= r.status_code < 300:
        raise SendError(f"HTTP {r.status_code}: {r.text[:200]}", permanent=r.status_code in (401, 403))
    return r


def send_chat(channel: str, target: str, messages: list[str], client: httpx.Client | None = None, cfg: DigestConfig | None = None,
              *, start: int = 0, on_sent=None) -> None:
    """Posts messages[start:] in order; on_sent(i) runs after message i went out (the caller records progress, so a
    retry after a failure sends only the messages that are still missing)."""
    cfg = cfg or config()
    own = client is None
    client = client or net_guard.guarded_client(TIMEOUT_S)
    try:
        for i in range(start, len(messages)):
            m = messages[i]
            if channel == "slack":
                r = _post(client, target, {"text": m, "unfurl_links": False, "unfurl_media": False})
                if r.text.strip() not in ("", "ok"):
                    raise SendError(f"Slack: {r.text[:200]}", permanent=r.text.strip() in ("no_service", "invalid_token", "channel_not_found"))
            elif channel == "discord":
                _post(client, target, {"content": m, "allowed_mentions": {"parse": []}, "flags": 4})  # 4: no embeds
            elif channel == "telegram":
                if not cfg.telegram_enabled:
                    raise SendError("Telegram delivery is not configured (DIGEST_TELEGRAM_BOT_TOKEN)")
                r = _post(client, f"https://api.telegram.org/bot{cfg.telegram_token}/sendMessage",
                          {"chat_id": target, "text": m, "parse_mode": "HTML", "disable_web_page_preview": True}, gone=(400, 403, 404))
                if not r.json().get("ok"):
                    raise SendError(f"Telegram: {r.text[:200]}")
            else:
                raise SendError(f"unknown channel {channel!r}", permanent=True)
            if on_sent is not None:
                on_sent(i)
            if i + 1 < len(messages):
                time.sleep(1.0)  # Discord and Telegram allow about one message per second per chat
    finally:
        if own:
            client.close()


def parts(sub: dict, r: Rendered) -> int:
    """How many separate sends a rendered digest takes (e-mail: one; chat: one per message)."""
    return 1 if sub["channel"] == "email" else len(r.messages or [r.text])


def deliver(sub: dict, r: Rendered, *, unsubscribe_url: str | None, client: httpx.Client | None = None, smtp_factory=None,
            cfg: DigestConfig | None = None, start: int = 0, on_sent=None) -> None:
    """Sends part start and the ones after it; on_sent(i) after each part that went out."""
    cfg = cfg or config()
    if sub["channel"] == "email":
        if start < 1:
            send_email(email_message(cfg, sub["target"], r.subject, r.text, r.html, unsubscribe_url), cfg, smtp_factory)
            if on_sent is not None:
                on_sent(0)
    else:
        send_chat(sub["channel"], sub["target"], r.messages or [r.text], client, cfg, start=start, on_sent=on_sent)


def code_message(lang: str, code: str, manage_url: str) -> str:
    """The confirmation message of a chat target (plain text: valid in Slack, Discord and Telegram HTML)."""
    if lang == "de":
        return (f"Open Company Facts: Jemand (hoffentlich Sie) möchte den Digest an diesen Chat senden lassen. "
                f"Bestätigungscode: {code}\nGeben Sie ihn unter {manage_url} ein (24 Stunden gültig). "
                "Ohne Bestätigung wird nichts gesendet; waren Sie das nicht, ignorieren Sie diese Nachricht.")
    return (f"Open Company Facts: someone (hopefully you) wants the digest sent to this chat. Confirmation code: {code}\n"
            f"Enter it at {manage_url} (valid for 24 hours). Nothing is sent before it is confirmed; if this was not you, "
            "ignore this message.")
