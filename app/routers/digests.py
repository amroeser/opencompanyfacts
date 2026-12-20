"""Fundamentals digest subscriptions (app/digest): a summary of what is new for followed companies, indices and saved
searches, by e-mail, Slack, Discord or Telegram, daily, twice daily or weekly. No account needed: creating a
subscription returns a manage token (shown once) for the X-Digest-Token header; with an API key the subscription also
belongs to the key's owner (needed to follow saved searches; listed at /v1/me/digests).

  GET    /v1/digests/options            channels this server can send, cadences, sections, limits
  POST   /v1/digests                    subscribe (pending until confirmed: e-mail by the link in the confirmation mail,
                                         Slack/Discord/Telegram by the 6-digit code posted to the chat; nothing else is sent before)
  POST   /v1/digests/preview            preview of an unsaved configuration (?format=html|text|json|slack|discord|telegram)
  GET    /v1/digests/confirm            confirmation page (the button posts back); POST confirms
  GET    /v1/digests/unsubscribe        unsubscribe page; POST unsubscribes (also RFC 8058 one-click from mail clients)
  GET    /v1/me/digests                 the API key owner's subscriptions
  GET    /v1/digests/{id}               one subscription (X-Digest-Token or the owner's API key)
  POST   /v1/digests/{id}               change cadence, hour, language, sections, items, pause/resume
  DELETE /v1/digests/{id}               delete (with everything sent)
  GET    /v1/digests/{id}/preview       what the next digest would hold now, without sending or marking anything
  GET    /v1/digests/{id}/sends         the last sends (sent, empty, failed)
  POST   /v1/digests/{id}/test          a short test message to the channel (at most every 10 minutes)
  POST   /v1/digests/{id}/verify        confirm a chat target with the code posted to it ({"code": "123456"})
  POST   /v1/digests/{id}/confirm-again the confirmation again (mail: at most hourly; chat code: at most one per chat and day)

Limits: at most 20 digests per e-mail address and 3 per chat target, one confirmation per target and day. Without
DIGEST_SECRET (or API_KEY_PEPPER) the digest is switched off: every route but /options answers 503.
"""
from __future__ import annotations

import hmac
import html
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import parse_qs

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field, field_validator

from app.core import auth
from app.db import connect
from app.digest import channels, content, render, run, schedule, tokens
from app.digest.config import config
from app.i18n import tl

router = APIRouter(tags=["digests"])

Channel = Literal["email", "slack", "discord", "telegram"]
Cadence = Literal["daily", "twice_daily", "weekly"]
SectionKey = Literal["restatements", "guidance", "filings", "insiders", "holdings", "consensus", "price_moves", "stories",
                     "regulation", "searches"]
Format = Literal["html", "text", "json", "slack", "discord", "telegram"]
MAX_ITEMS = 1000
MAX_PER_TARGET = 20
MAX_PER_CHAT_TARGET = 3
CODE_ATTEMPTS = 5
TEST_COOLDOWN = timedelta(minutes=10)
CONFIRM_COOLDOWN = timedelta(hours=1)
TOKEN_HEADER = "x-digest-token"


class ItemIn(BaseModel):
    kind: Literal["company", "index", "saved_search"]
    ref: str = Field(min_length=1, max_length=120, description="Company id or slug, index code, saved search id.")


class ItemOut(BaseModel):
    kind: str
    ref: str
    label: str | None = None


class Settings(BaseModel):
    cadence: Cadence = "daily"
    lang: Literal["en", "de"] = "en"
    send_hour: int = Field(7, ge=0, le=23, description="Local hour of the digest (twice daily: also 12 hours later).")
    weekday: int = Field(0, ge=0, le=6, description="Weekly digests: 0 = Monday.")
    timezone: str = Field("Europe/Berlin", max_length=64)
    sections: list[SectionKey] = Field(default_factory=list, description="Empty: every section.")
    min_importance: int = Field(60, ge=0, le=100, description="News stories from this importance (0-100) on.")
    label: str | None = Field(None, max_length=80)
    items: list[ItemIn] = Field(default_factory=list, max_length=MAX_ITEMS)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if not schedule.valid_timezone(v):
            raise ValueError("unknown time zone (use an IANA name such as Europe/Berlin)")
        return v


class DigestIn(Settings):
    channel: Channel
    target: str = Field(min_length=3, max_length=500, description="E-mail address, Slack/Discord incoming-webhook URL or Telegram chat id.")


class PreviewIn(Settings):
    channel: Channel = "email"


class DigestUpdate(BaseModel):
    cadence: Cadence | None = None
    lang: Literal["en", "de"] | None = None
    send_hour: int | None = Field(None, ge=0, le=23)
    weekday: int | None = Field(None, ge=0, le=6)
    timezone: str | None = Field(None, max_length=64)
    sections: list[SectionKey] | None = None
    min_importance: int | None = Field(None, ge=0, le=100)
    label: str | None = Field(None, max_length=80)
    items: list[ItemIn] | None = Field(None, max_length=MAX_ITEMS)
    paused: bool | None = Field(None, description="true pauses, false resumes (also after failures).")

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and not schedule.valid_timezone(v):
            raise ValueError("unknown time zone (use an IANA name such as Europe/Berlin)")
        return v


class DigestOut(BaseModel):
    id: str
    label: str | None
    channel: str
    target: str = Field(description="Masked: the full address or webhook URL is never shown again.")
    cadence: str
    lang: str
    send_hour: int
    weekday: int
    timezone: str
    sections: list[str]
    min_importance: int
    status: Literal["pending", "active", "paused", "unsubscribed"]
    items: list[ItemOut]
    next_due_at: datetime | None
    last_sent_at: datetime | None
    last_error: str | None
    confirmed_at: datetime | None
    created_at: datetime


class DigestCreated(DigestOut):
    manage_token: str = Field(description="Shown once. Send it in the X-Digest-Token header to change or delete the subscription.")


class SendOut(BaseModel):
    at: datetime
    kind: str
    status: str
    items: int
    dropped: int
    bytes: int | None
    error: str | None


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=12, description="The 6-digit code posted to the chat.")


class Options(BaseModel):
    enabled: bool = Field(True, description="false: DIGEST_SECRET is not set on this server, nothing can be subscribed.")
    channels: dict[str, bool]
    cadences: list[dict[str, str]]
    sections: list[dict[str, str]]
    max_items: int
    max_companies: int
    max_bytes: int


# ───────────────────────── helpers ─────────────────────────

def _require_enabled() -> None:
    if not config().enabled:
        raise HTTPException(503, tl("The digest is switched off on this server (DIGEST_SECRET is not set).",
                                    "Der Digest ist auf diesem Server abgeschaltet (DIGEST_SECRET ist nicht gesetzt)."))


def _uuid(v: str) -> str:
    try:
        return str(uuid.UUID(v))
    except ValueError as exc:
        raise HTTPException(404, tl("Digest subscription not found", "Digest-Abo nicht gefunden")) from exc


def _user_id(conn, request: Request) -> str | None:
    key: auth.KeyInfo | None = getattr(request.state, "api_key", None)
    if key is None:
        return None
    r = conn.execute("select user_id::text from api_keys where id = %s", (key.id,)).fetchone()
    return r["user_id"] if r else None


def _load(conn, sub_id: str) -> dict | None:
    return conn.execute(f"select {run.SUB_COLS}, manage_hash from digest_subscriptions where id = %s", (sub_id,)).fetchone()


def _authorized(conn, request: Request, sub_id: str) -> dict:
    """The subscription, if the caller holds its manage token or is its owner (API key); else 404 (no probing)."""
    _require_enabled()
    sub = _load(conn, _uuid(sub_id))
    if sub:
        token = request.headers.get(TOKEN_HEADER)
        if token:
            hashes = tokens.manage_hashes(token.strip())
            if any(hmac.compare_digest(h, sub["manage_hash"]) for h in hashes):
                if sub["manage_hash"] != hashes[0]:  # made with a previous secret: store it under the current one
                    conn.execute("update digest_subscriptions set manage_hash = %s where id = %s", (hashes[0], sub["id"]))
                    conn.commit()
                return sub
        uid = _user_id(conn, request)
        if uid and sub["user_id"] == uid:
            return sub
    raise HTTPException(404, tl("Digest subscription not found", "Digest-Abo nicht gefunden"))


def _out(conn, sub: dict) -> DigestOut:
    items = [ItemOut(**i) for i in run.load_items(conn, sub["id"])]
    return DigestOut(id=sub["id"], label=sub["label"], channel=sub["channel"], target=channels.mask(sub["channel"], sub["target"]),
                     cadence=sub["cadence"], lang=sub["lang"], send_hour=sub["send_hour"], weekday=sub["weekday"],
                     timezone=sub["timezone"], sections=list(sub["sections"] or []), min_importance=sub["min_importance"],
                     status=sub["status"], items=items, next_due_at=sub["next_due_at"], last_sent_at=sub["last_sent_at"],
                     last_error=sub["last_error"], confirmed_at=sub["confirmed_at"], created_at=sub["created_at"])


def _resolve_items(conn, items: list[ItemIn], user_id: str | None) -> list[dict]:
    """Checked items with labels: company slugs become ids, unknown refs are refused (422)."""
    out: dict[tuple[str, str], dict] = {}
    bad: list[str] = []
    comp = [i.ref for i in items if i.kind == "company"]
    if comp:
        rows = conn.execute(
            """select coalesce(m.id, c.id)::text as id, coalesce(m.name, c.name) as name, c.id::text as raw_id, c.slug
               from companies c left join companies m on m.id = c.merged_into_id
               where c.slug = any(%s) or c.id::text = any(%s)""", (comp, comp)).fetchall()
        found = {r["slug"]: r for r in rows} | {r["raw_id"]: r for r in rows}
        for ref in comp:
            r = found.get(ref)
            if r:
                out[("company", r["id"])] = {"kind": "company", "ref": r["id"], "label": r["name"]}
            else:
                bad.append(f"company {ref}")
    idx = [i.ref.upper() for i in items if i.kind == "index"]
    if idx:
        known = {r["code"]: r["name"] for r in conn.execute("select code, name from indices where upper(code) = any(%s)", (idx,)).fetchall()}
        for ref in idx:
            code = next((c for c in known if c.upper() == ref), None)
            if code:
                out[("index", code)] = {"kind": "index", "ref": code, "label": known[code]}
            else:
                bad.append(f"index {ref}")
    ss = [i.ref for i in items if i.kind == "saved_search"]
    if ss:
        if not user_id:
            raise HTTPException(422, tl("Saved searches belong to an API key owner: send your API key to follow them.",
                                        "Gespeicherte Suchen gehören dem Inhaber eines API-Schlüssels: senden Sie Ihren Schlüssel, um ihnen zu folgen."))
        known = {r["id"]: r["name"] for r in conn.execute(
            "select id::text, name from saved_searches where user_id = %s and id::text = any(%s)", (user_id, ss)).fetchall()}
        for ref in ss:
            if ref in known:
                out[("saved_search", ref)] = {"kind": "saved_search", "ref": ref, "label": known[ref]}
            else:
                bad.append(f"saved search {ref}")
    if bad:
        raise HTTPException(422, tl(f"Unknown items: {', '.join(bad[:20])}", f"Unbekannte Einträge: {', '.join(bad[:20])}"))
    return list(out.values())


def _save_items(conn, sub_id: str, items: list[dict]) -> None:
    conn.execute("delete from digest_items where subscription_id = %s", (sub_id,))
    if items:
        conn.cursor().executemany("insert into digest_items (subscription_id, kind, ref, label) values (%s, %s, %s, %s)",
                                  [(sub_id, i["kind"], i["ref"], i["label"]) for i in items])


def _check_target(body: DigestIn) -> str:
    target = body.target.strip()
    if body.channel == "email":
        from email_validator import EmailNotValidError, validate_email

        try:
            target = validate_email(target, check_deliverability=False).normalized
        except EmailNotValidError as e:
            raise HTTPException(422, tl(f"Invalid e-mail address: {e}", f"Ungültige E-Mail-Adresse: {e}")) from e
    problem = channels.check_target(body.channel, target)
    if problem:
        raise HTTPException(422, problem)
    return target


def _preview_response(dg: content.Digest, r: render.Rendered, fmt: str) -> Response:
    headers = {"Cache-Control": "no-store"}
    if fmt == "html":
        return HTMLResponse(r.html or "", headers={**headers, "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"})
    if fmt == "text":
        return PlainTextResponse(r.text, headers=headers)
    body = {"subject": r.subject, "window": {"from": dg.since.isoformat(), "to": dg.until.isoformat()},
            "companies": len(dg.companies), "items": len(r.shown), "dropped": len(r.dropped), "bytes": r.bytes, "notes": dg.notes,
            "events": [{"section": e.section, "company": e.company, "headline": e.headline, "lines": e.lines, "url": e.url,
                        "keys": e.keys} for e in r.shown]}
    if fmt in ("slack", "discord", "telegram"):
        body["messages"] = r.messages
    return Response(json.dumps(body, ensure_ascii=False, default=str), media_type="application/json", headers=headers)


def _action(path: str) -> str:
    """Absolute form target: DIGEST_API_URL holds the public address with any path prefix of the API."""
    return html.escape(config().api_url + path, quote=True)


def _page(lang: str, title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<meta name="robots" content="noindex"><title>{html.escape(title)}</title></head>'
        '<body style="font-family:Arial,Helvetica,sans-serif;max-width:560px;margin:40px auto;padding:0 16px;line-height:1.5">'
        f"<h1 style=\"font-size:20px\">{html.escape(title)}</h1>{body}</body></html>",
        status_code=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


async def _form_token(request: Request, token: str | None) -> str | None:
    if token:
        return token
    try:
        form = parse_qs((await request.body()).decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return None
    return (form.get("token") or [None])[0]


# ───────────────────────── routes ─────────────────────────

@router.get("/v1/digests/options", response_model=Options)
def options() -> Options:
    cfg = config()
    on = cfg.enabled
    return Options(enabled=on, channels={"email": on and cfg.email_enabled, "slack": on, "discord": on, "telegram": on and cfg.telegram_enabled},
                   cadences=[{"key": "daily", "label": tl("Daily", "Täglich")}, {"key": "twice_daily", "label": tl("Twice a day", "Zweimal täglich")},
                             {"key": "weekly", "label": tl("Weekly", "Wöchentlich")}],
                   sections=[{"key": k, "label": tl(v[0], v[1])} for k, v in content.SECTIONS.items()],
                   max_items=MAX_ITEMS, max_companies=content.MAX_COMPANIES, max_bytes=cfg.max_bytes)


@router.post("/v1/digests", response_model=DigestCreated, status_code=201)
def create(body: DigestIn, request: Request, background: BackgroundTasks) -> DigestCreated:
    _require_enabled()
    target = _check_target(body)
    now = datetime.now(UTC)
    token = tokens.new_manage_token()
    chat = body.channel != "email"
    limit = MAX_PER_CHAT_TARGET if chat else MAX_PER_TARGET
    with connect() as conn:
        uid = _user_id(conn, request)
        items = _resolve_items(conn, body.items, uid)
        # one transaction per target at a time: two parallel requests cannot both pass the limits below
        conn.execute("select pg_advisory_xact_lock(hashtextextended('digest-target:' || %s, 0))", (target,))
        n = conn.execute("select count(*) as n from digest_subscriptions where target = %s and status <> 'unsubscribed'", (target,)).fetchone()["n"]
        if n >= limit:
            raise HTTPException(409, tl(f"At most {limit} digests per {'chat' if chat else 'address'}; change or delete one first.",
                                        f"Höchstens {limit} Digests je {'Chat' if chat else 'Adresse'}; bitte zuerst einen ändern oder löschen."))
        # one confirmation per target and day: this API must not be a way to flood someone's inbox or chat
        recent = (run.confirm_sent_to_target_recently(conn, target, now) or conn.execute(
            """select 1 from digest_subscriptions where target = %s and status = 'pending'
               and created_at > now() - interval '1 day'""", (target,)).fetchone() is not None)
        if recent:
            raise HTTPException(409, tl("A confirmation was sent to this target in the last 24 hours; confirm it or try again tomorrow.",
                                        "An dieses Ziel ging in den letzten 24 Stunden schon eine Bestätigung; bitte bestätigen oder morgen erneut versuchen."))
        r = conn.execute(
            """insert into digest_subscriptions (user_id, manage_hash, label, lang, cadence, send_hour, weekday, timezone, channel, target,
                                                 sections, min_importance, status, next_due_at, confirmed_at)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', null, null) returning id::text""",
            (uid, tokens.manage_hash(token), body.label, body.lang, body.cadence, body.send_hour, body.weekday, body.timezone,
             body.channel, target, list(body.sections), body.min_importance)).fetchone()
        _save_items(conn, r["id"], items)
        conn.commit()
        sub = _load(conn, r["id"])
        out = _out(conn, sub)
    if chat or config().email_enabled:
        background.add_task(_send_confirmation, r["id"])
    return DigestCreated(**out.model_dump(), manage_token=token)


def _send_confirmation(sub_id: str) -> None:
    with connect() as conn:
        sub = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id = %s and status = 'pending'", (sub_id,)).fetchone()
        if sub and sub["confirm_sent_at"] is None:
            run.send_confirmation(conn, sub, datetime.now(UTC))
            conn.commit()


@router.post("/v1/digests/preview")
def preview_unsaved(body: PreviewIn, request: Request, format: Format = Query("html")) -> Response:
    """What a digest with these settings would hold now (one period back), without saving or sending anything."""
    _require_enabled()
    ch = body.channel if format in ("slack", "discord", "telegram") else ("email" if format in ("html", "text") else body.channel)
    if format in ("slack", "discord", "telegram"):
        ch = format
    with connect() as conn:
        uid = _user_id(conn, request)
        items = _resolve_items(conn, body.items, uid)
        sub = {"id": None, "user_id": uid, "lang": body.lang, "cadence": body.cadence, "sections": list(body.sections),
               "min_importance": body.min_importance, "last_sent_at": None, "last_attempt_at": None, "channel": ch}
        dg, r = run.build(conn, sub, items, datetime.now(UTC), ch)
    return _preview_response(dg, r, format)


@router.get("/v1/digests/confirm", response_class=HTMLResponse, include_in_schema=False)
def confirm_page(token: str = Query("", max_length=300)) -> HTMLResponse:
    if not config().enabled:
        return _page("en", "Digest switched off", "<p>The digest is switched off on this server.</p>", 503)
    sid = tokens.verify(token, "confirm")
    if not sid:
        return _page("en", "Link expired or invalid", "<p>This confirmation link is not valid (any more). Subscribe again to get a new one.</p>"
                     "<p lang=\"de\">Dieser Bestätigungslink ist nicht (mehr) gültig. Bestellen Sie den Digest erneut, um einen neuen zu erhalten.</p>", 400)
    with connect() as conn:
        sub = conn.execute("select lang, status from digest_subscriptions where id::text = %s", (sid,)).fetchone()
    if not sub:
        return _page("en", "Subscription not found", "<p>This subscription no longer exists.</p>", 404)
    de = sub["lang"] == "de"
    if sub["status"] != "pending":
        return _page(sub["lang"], "Bereits bestätigt" if de else "Already confirmed", "<p>" + ("Dieser Digest ist bereits bestätigt." if de else "This digest is already confirmed.") + "</p>")
    form = (f'<form method="post" action="{_action("/v1/digests/confirm")}"><input type="hidden" name="token" value="{html.escape(token, quote=True)}">'
            f'<button type="submit" style="font-size:16px;padding:8px 16px">{"Digest bestätigen" if de else "Confirm the digest"}</button></form>')
    return _page(sub["lang"], "Digest bestätigen" if de else "Confirm your digest",
                 "<p>" + ("Ein Klick, dann senden wir Ihnen den Digest." if de else "One click and we start sending your digest.") + "</p>" + form)


@router.post("/v1/digests/confirm", response_class=HTMLResponse, include_in_schema=False)
async def confirm(request: Request, token: str | None = Query(None, max_length=300)) -> HTMLResponse:
    if not config().enabled:
        return _page("en", "Digest switched off", "<p>The digest is switched off on this server.</p>", 503)
    sid = tokens.verify(await _form_token(request, token) or "", "confirm")
    if not sid:
        return _page("en", "Link expired or invalid", "<p>This confirmation link is not valid (any more).</p>", 400)
    now = datetime.now(UTC)
    with connect() as conn:
        sub = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id::text = %s", (sid,)).fetchone()
        if not sub:
            return _page("en", "Subscription not found", "<p>This subscription no longer exists.</p>", 404)
        if sub["status"] == "pending":
            nxt = schedule.next_slot(now, sub["cadence"], sub["send_hour"], sub["weekday"], sub["timezone"])
            conn.execute("""update digest_subscriptions set status = 'active', confirmed_at = %s, next_due_at = %s, updated_at = %s
                            where id = %s""", (now, nxt, now, sub["id"]))
            conn.commit()
            sub["next_due_at"] = nxt
    de = sub["lang"] == "de"
    when = sub["next_due_at"].strftime("%Y-%m-%d %H:%M UTC") if sub["next_due_at"] else ""
    return _page(sub["lang"], "Bestätigt" if de else "Confirmed",
                 "<p>" + (f"Danke. Der erste Digest kommt am {when}." if de else f"Thank you. The first digest arrives on {when}.") + "</p>")


@router.get("/v1/digests/unsubscribe", response_class=HTMLResponse, include_in_schema=False)
def unsubscribe_page(token: str = Query("", max_length=300)) -> HTMLResponse:
    """A page with a button: link scanners in mail systems open links, and must not unsubscribe anybody."""
    if not config().enabled:
        return _page("en", "Digest switched off", "<p>The digest is switched off on this server.</p>", 503)
    sid = tokens.verify(token, "unsub")
    if not sid:
        return _page("en", "Invalid link", "<p>This unsubscribe link is not valid.</p>", 400)
    with connect() as conn:
        sub = conn.execute("select lang, status from digest_subscriptions where id::text = %s", (sid,)).fetchone()
    if not sub or sub["status"] == "unsubscribed":
        return _page(sub["lang"] if sub else "en", "Unsubscribed", "<p>You will not receive this digest any more.</p>"
                     "<p lang=\"de\">Sie erhalten diesen Digest nicht mehr.</p>")
    de = sub["lang"] == "de"
    form = (f'<form method="post" action="{_action("/v1/digests/unsubscribe")}"><input type="hidden" name="token" value="{html.escape(token, quote=True)}">'
            f'<button type="submit" style="font-size:16px;padding:8px 16px">{"Abmelden" if de else "Unsubscribe"}</button></form>')
    return _page(sub["lang"], "Digest abbestellen" if de else "Unsubscribe from the digest", form)


@router.post("/v1/digests/unsubscribe", response_class=HTMLResponse, include_in_schema=False)
async def unsubscribe(request: Request, token: str | None = Query(None, max_length=300)) -> HTMLResponse:
    """The button of the page, and RFC 8058 one-click (POST with the token in the URL, body List-Unsubscribe=One-Click)."""
    if not config().enabled:
        return _page("en", "Digest switched off", "<p>The digest is switched off on this server.</p>", 503)
    sid = tokens.verify(await _form_token(request, token) or "", "unsub")
    if not sid:
        return _page("en", "Invalid link", "<p>This unsubscribe link is not valid.</p>", 400)
    with connect() as conn:
        r = conn.execute("""update digest_subscriptions set status = 'unsubscribed', next_due_at = null, updated_at = now()
                            where id::text = %s returning lang""", (sid,)).fetchone()
        conn.commit()
    de = bool(r and r["lang"] == "de")
    return _page("de" if de else "en", "Abgemeldet" if de else "Unsubscribed",
                 "<p>" + ("Sie erhalten diesen Digest nicht mehr." if de else "You will not receive this digest any more.") + "</p>")


@router.get("/v1/me/digests", response_model=list[DigestOut])
def my_digests(request: Request) -> list[DigestOut]:
    with connect() as conn:
        uid = _user_id(conn, request)
        if not uid:
            raise HTTPException(401, tl("Send an API key in the X-API-Key header.", "Senden Sie einen API-Schlüssel im Header X-API-Key."))
        subs = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where user_id = %s order by created_at desc", (uid,)).fetchall()
        return [_out(conn, s) for s in subs]


@router.get("/v1/digests/{sub_id}", response_model=DigestOut)
def get_digest(sub_id: str, request: Request) -> DigestOut:
    with connect() as conn:
        return _out(conn, _authorized(conn, request, sub_id))


@router.post("/v1/digests/{sub_id}", response_model=DigestOut)
def update_digest(sub_id: str, body: DigestUpdate, request: Request) -> DigestOut:
    now = datetime.now(UTC)
    with connect() as conn:
        sub = _authorized(conn, request, sub_id)
        if sub["status"] == "unsubscribed":
            raise HTTPException(409, tl("This digest was unsubscribed; subscribe again.", "Dieser Digest wurde abbestellt; bitte neu bestellen."))
        fields = body.model_dump(exclude_unset=True, exclude={"items", "paused"})
        for k, v in fields.items():
            if v is not None or k == "label":
                sub[k] = list(v) if k == "sections" else v
        status = sub["status"]
        if body.paused is True and status == "active":
            status = "paused"
        elif body.paused is False and status == "paused":
            status = "active"
        nxt = (schedule.next_slot(now, sub["cadence"], sub["send_hour"], sub["weekday"], sub["timezone"]) if status == "active" else None)
        conn.execute(
            """update digest_subscriptions set label = %s, lang = %s, cadence = %s, send_hour = %s, weekday = %s, timezone = %s,
                      sections = %s, min_importance = %s, status = %s, next_due_at = %s, fail_count = case when %s = 'active' then 0 else fail_count end,
                      updated_at = %s where id = %s""",
            (sub["label"], sub["lang"], sub["cadence"], sub["send_hour"], sub["weekday"], sub["timezone"], list(sub["sections"] or []),
             sub["min_importance"], status, nxt, status, now, sub["id"]))
        if body.items is not None:
            _save_items(conn, sub["id"], _resolve_items(conn, body.items, sub["user_id"]))  # saved searches: the owner's only
        conn.commit()
        return _out(conn, _load(conn, sub["id"]))


@router.delete("/v1/digests/{sub_id}", status_code=204)
def delete_digest(sub_id: str, request: Request) -> Response:
    with connect() as conn:
        sub = _authorized(conn, request, sub_id)
        conn.execute("delete from digest_subscriptions where id = %s", (sub["id"],))
        conn.commit()
    return Response(status_code=204)


@router.get("/v1/digests/{sub_id}/preview")
def preview(sub_id: str, request: Request, format: Format = Query("html")) -> Response:
    """The digest as it would be sent now (same window, same dedupe), without sending it or marking anything as sent."""
    with connect() as conn:
        sub = _authorized(conn, request, sub_id)
        ch = format if format in ("slack", "discord", "telegram") else ("email" if format in ("html", "text") else sub["channel"])
        dg, r = run.build(conn, sub, run.load_items(conn, sub["id"]), datetime.now(UTC), ch)
    return _preview_response(dg, r, format)


@router.get("/v1/digests/{sub_id}/sends", response_model=list[SendOut])
def sends(sub_id: str, request: Request, limit: int = Query(50, ge=1, le=200)) -> list[SendOut]:
    with connect() as conn:
        sub = _authorized(conn, request, sub_id)
        rows = conn.execute("""select at, kind, status, items, dropped, bytes, error from digest_sends where subscription_id = %s
                               order by at desc limit %s""", (sub["id"], limit)).fetchall()
    return [SendOut(**r) for r in rows]


@router.post("/v1/digests/{sub_id}/test")
def send_test(sub_id: str, request: Request) -> dict:
    now = datetime.now(UTC)
    with connect() as conn:
        sub = _authorized(conn, request, sub_id)
        if sub["status"] != "active" or not sub["confirmed_at"]:
            raise HTTPException(409, tl("Only an active (confirmed, not paused) digest can be tested.",
                                        "Nur ein aktiver (bestätigter, nicht pausierter) Digest kann getestet werden."))
        if sub["test_sent_at"] and now - sub["test_sent_at"] < TEST_COOLDOWN:
            raise HTTPException(429, tl("One test message every 10 minutes.", "Eine Testnachricht alle 10 Minuten."))
        de = sub["lang"] == "de"
        lk = run.links(sub["id"])
        when = sub["next_due_at"].strftime("%Y-%m-%d %H:%M UTC") if sub["next_due_at"] else "–"
        text = ((f"Testnachricht von Open Company Facts: Ihr Digest ist eingerichtet. Nächster Digest: {when}.\nAbmelden: {lk['unsubscribe']}")
                if de else (f"Test message from Open Company Facts: your digest is set up. Next digest: {when}.\nUnsubscribe: {lk['unsubscribe']}"))
        rd = render.Rendered(subject="Open Company Facts: Testnachricht" if de else "Open Company Facts: test message", text=text,
                             html=f"<p>{html.escape(text).replace(chr(10), '<br>')}</p>" if sub["channel"] == "email" else None,
                             messages=[html.escape(text, quote=False) if sub["channel"] == "telegram" else text])
        conn.execute("update digest_subscriptions set test_sent_at = %s where id = %s", (now, sub["id"]))
        conn.commit()
        try:
            channels.deliver(sub, rd, unsubscribe_url=lk["unsubscribe"])
        except channels.SendError as e:
            run._log_send(conn, sub["id"], "test", "failed", error=str(e))
            conn.commit()
            raise HTTPException(502, tl(f"The channel refused the test message: {e}", f"Der Kanal hat die Testnachricht abgelehnt: {e}")) from e
        run._log_send(conn, sub["id"], "test", "sent", items=0, size=len(text))
        conn.commit()
    return {"sent": True}


@router.post("/v1/digests/{sub_id}/verify", response_model=DigestOut)
def verify_code(sub_id: str, body: CodeIn, request: Request) -> DigestOut:
    """Confirms a Slack, Discord or Telegram digest with the 6-digit code posted to the chat (24 hours valid, 5 tries)."""
    now = datetime.now(UTC)
    with connect() as conn:
        sub = _authorized(conn, request, sub_id)
        if sub["status"] != "pending":
            raise HTTPException(409, tl("This digest is not waiting for confirmation.", "Dieser Digest wartet nicht auf eine Bestätigung."))
        if sub["channel"] == "email":
            raise HTTPException(409, tl("An e-mail digest is confirmed with the link in the confirmation mail.",
                                        "Ein E-Mail-Digest wird über den Link in der Bestätigungsmail bestätigt."))
        st = conn.execute("""select confirm_code_hash, confirm_code_expires_at, confirm_attempts from digest_subscriptions
                             where id = %s for update""", (sub["id"],)).fetchone()
        if not st["confirm_code_hash"] or not st["confirm_code_expires_at"] or st["confirm_code_expires_at"] < now:
            raise HTTPException(410, tl("No valid code: request a new one (confirm-again).", "Kein gültiger Code: bitte einen neuen anfordern (confirm-again)."))
        if st["confirm_attempts"] >= CODE_ATTEMPTS:
            raise HTTPException(429, tl("Too many wrong codes: request a new one (confirm-again).",
                                        "Zu viele falsche Codes: bitte einen neuen anfordern (confirm-again)."))
        if not any(hmac.compare_digest(h, st["confirm_code_hash"]) for h in tokens.code_hashes(sub["id"], body.code)):
            conn.execute("update digest_subscriptions set confirm_attempts = confirm_attempts + 1 where id = %s", (sub["id"],))
            conn.commit()
            raise HTTPException(422, tl("Wrong code.", "Falscher Code."))
        nxt = schedule.next_slot(now, sub["cadence"], sub["send_hour"], sub["weekday"], sub["timezone"])
        conn.execute("""update digest_subscriptions set status = 'active', confirmed_at = %s, next_due_at = %s, updated_at = %s,
                        confirm_code_hash = null, confirm_code_expires_at = null, confirm_attempts = 0 where id = %s""",
                     (now, nxt, now, sub["id"]))
        conn.commit()
        return _out(conn, _load(conn, sub["id"]))


@router.post("/v1/digests/{sub_id}/confirm-again")
def confirm_again(sub_id: str, request: Request) -> dict:
    now = datetime.now(UTC)
    with connect() as conn:
        sub = _authorized(conn, request, sub_id)
        if sub["status"] != "pending":
            raise HTTPException(409, tl("Only a pending digest needs confirmation.", "Nur ein unbestätigter Digest braucht eine Bestätigung."))
        if sub["channel"] == "email":
            if not config().email_enabled:
                raise HTTPException(409, tl("E-mail delivery is not configured on this server.", "Der E-Mail-Versand ist auf diesem Server nicht eingerichtet."))
            if sub["confirm_sent_at"] and now - sub["confirm_sent_at"] < CONFIRM_COOLDOWN:
                raise HTTPException(429, tl("The confirmation mail can be sent again once an hour.", "Die Bestätigungsmail kann einmal pro Stunde erneut gesendet werden."))
        else:
            conn.execute("select pg_advisory_xact_lock(hashtextextended('digest-target:' || %s, 0))", (sub["target"],))
            if run.confirm_sent_to_target_recently(conn, sub["target"], now):
                raise HTTPException(429, tl("One confirmation code per chat and day; try again tomorrow.",
                                            "Ein Bestätigungscode je Chat und Tag; bitte morgen erneut versuchen."))
        ok = run.send_confirmation(conn, sub, now)
        conn.commit()
    if ok is None:
        raise HTTPException(409, tl("A confirmation is being sent right now.", "Eine Bestätigung wird gerade gesendet."))
    if not ok:
        raise HTTPException(502, tl("The confirmation could not be sent; try again later.", "Die Bestätigung konnte nicht gesendet werden; bitte später erneut versuchen."))
    return {"sent": True}
