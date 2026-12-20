"""The digest job (worker: every 15 minutes): confirmation mails, due digests, clean-up.

    python -m app.digest run [--max-minutes 10]
    python -m app.digest preview <subscription id> [--format text|html|slack|discord|telegram]

A subscription is due at its next slot (app.digest.schedule). A digest that finds nothing new is not sent (the run
is logged as 'empty'); a send that fails is retried after 30 minutes, twice, then the slot is skipped; a permanent
failure (webhook deleted, bot blocked, address refused) or eight failures in a row (unexpected errors of the job
included) pause the subscription. A digest of several chat messages goes through digest_outbox: each message sent is
recorded at once, a retry sends only the missing ones. A confirmation is sent once per pending subscription: the
double opt-in mail, or a 6-digit code to a chat target (Slack, Discord, Telegram), at most one per target and day
(again only on request); pending subscriptions that nobody confirmed are deleted after 14 days. Sent-event keys are
kept 180 days, send logs 400 days. Without DIGEST_SECRET (or API_KEY_PEPPER) the job does nothing.
"""
from __future__ import annotations

import argparse
import html
import logging
import sys
import time
from datetime import UTC, datetime, timedelta

from app.db import connect
from app.digest import channels, content, render, schedule, tokens
from app.digest.config import config

log = logging.getLogger("opencompanyfacts.digest")
RETRY_AFTER = timedelta(minutes=30)
RETRIES_PER_SLOT = 3
PAUSE_AFTER_FAILURES = 8
PENDING_TTL = timedelta(days=14)
KEEP_EVENTS = timedelta(days=180)
KEEP_SENDS = timedelta(days=400)
LEASE = timedelta(minutes=20)        # a subscription being sent is not picked up by another run meanwhile
OUTBOX_TTL = timedelta(hours=24)     # the unsent rest of an older digest is dropped (its items come again)
CODE_TTL = timedelta(hours=24)       # chat confirmation code
CONFIRM_PER_TARGET = timedelta(days=1)  # at most one confirmation message (mail or code) per target in this time

SUB_COLS = """id::text, user_id::text, label, lang, cadence, send_hour, weekday, timezone, channel, target, sections,
              min_importance, status, confirm_sent_at, confirmed_at, next_due_at, last_sent_at, last_attempt_at,
              fail_count, last_error, test_sent_at, created_at, updated_at"""


def links(sub_id: str) -> dict[str, str]:
    cfg = config()
    return {"unsubscribe": f"{cfg.api_url}/v1/digests/unsubscribe?token={tokens.sign('unsub', sub_id)}",
            "confirm": f"{cfg.api_url}/v1/digests/confirm?token={tokens.sign('confirm', sub_id, tokens.CONFIRM_TTL_S)}",
            "manage": f"{cfg.web_url}/settings/digest"}


def load_items(conn, sub_id: str) -> list[dict]:
    return conn.execute("select kind, ref, label from digest_items where subscription_id = %s order by kind, ref", (sub_id,)).fetchall()


def build(conn, sub: dict, items: list[dict], now: datetime, channel: str | None = None, resolver=None
          ) -> tuple[content.Digest, render.Rendered]:
    cfg = config()
    since, until = schedule.window(now, sub["cadence"], sub.get("last_sent_at"))
    dg = content.collect(conn, sub, items, since, until, web_url=cfg.web_url, resolver=resolver)
    lk = links(sub["id"]) if sub.get("id") else {"unsubscribe": f"{cfg.api_url}/v1/digests/unsubscribe", "manage": f"{cfg.web_url}/settings/digest"}
    r = render.render(dg, channel or sub["channel"], unsubscribe_url=lk["unsubscribe"], manage_url=lk["manage"],
                      web_url=cfg.web_url, max_bytes=cfg.max_bytes)
    return dg, r


def _log_send(conn, sub_id: str, kind: str, status: str, *, since=None, until=None, items=0, dropped=0, size=None, error=None) -> None:
    conn.execute("""insert into digest_sends (subscription_id, kind, status, window_from, window_to, items, dropped, bytes, error)
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                 (sub_id, kind, status, since, until, items, dropped, size, (error or "")[:500] or None))


def _remember(conn, sub_id: str, keys: list[str], now: datetime) -> None:
    if keys:
        conn.execute("""insert into digest_sent_events (subscription_id, event_key, sent_at)
                        select %s, k, %s from unnest(%s::text[]) k on conflict do nothing""", (sub_id, now, list(set(keys))))


def _outbox(conn, sub_id: str) -> dict | None:
    return conn.execute("""select created_at, window_from, window_to, subject, body_text, body_html, messages, parts, sent_parts,
                                  event_keys, items, dropped, bytes from digest_outbox where subscription_id = %s""", (sub_id,)).fetchone()


def _fail(conn, sub: dict, e: Exception, now: datetime, nxt: datetime, *, permanent: bool, since=None, until=None, items=0) -> str:
    fails = sub["fail_count"] + 1
    _log_send(conn, sub["id"], "digest", "failed", since=since, until=until, items=items, error=str(e))
    if permanent or fails >= PAUSE_AFTER_FAILURES:
        conn.execute("delete from digest_outbox where subscription_id = %s", (sub["id"],))  # resumed later: a fresh digest
        conn.execute("""update digest_subscriptions set status = 'paused', fail_count = %s, last_error = %s, last_attempt_at = %s,
                        next_due_at = null where id = %s""", (fails, str(e)[:500], now, sub["id"]))
        log.warning("digest %s paused after %s failure(s): %s", sub["id"], fails, e)
        return "paused"
    retry_at = now + RETRY_AFTER if fails % RETRIES_PER_SLOT else nxt
    if retry_at == nxt:  # the slot is given up: the rest of this digest is not sent any more
        conn.execute("delete from digest_outbox where subscription_id = %s", (sub["id"],))
    conn.execute("""update digest_subscriptions set fail_count = %s, last_error = %s, last_attempt_at = %s, next_due_at = %s
                    where id = %s""", (fails, str(e)[:500], now, retry_at, sub["id"]))
    return "retry" if retry_at != nxt else "skipped"


def process_one(conn, sub: dict, now: datetime, *, client=None, smtp_factory=None, resolver=None) -> str:
    """Send (or skip) one due subscription. Returns 'sent', 'empty', 'cooldown', 'retry', 'skipped' or 'paused'.

    A digest to send is first written to digest_outbox and committed, with a lease on the subscription (next_due_at
    moves LEASE ahead, so no other run picks it up meanwhile). Each part (e-mail, chat message) that went out is
    recorded and committed at once. A retry continues an outbox younger than OUTBOX_TTL with the parts still missing;
    nothing the job does afterwards (an error, a rollback) can make it send a part again."""
    nxt = schedule.next_slot(now, sub["cadence"], sub["send_hour"], sub["weekday"], sub["timezone"])
    box = _outbox(conn, sub["id"])
    if box and now - box["created_at"] > OUTBOX_TTL:
        _log_send(conn, sub["id"], "digest", "failed", since=box["window_from"], until=box["window_to"], items=box["items"],
                  error=f"rest of the digest dropped after {box['sent_parts']} of {box['parts']} parts (older than 24 h)")
        conn.execute("delete from digest_outbox where subscription_id = %s", (sub["id"],))
        box = None
    if box is None:
        if schedule.in_cooldown(now, sub["cadence"], sub["last_sent_at"]):
            conn.execute("update digest_subscriptions set next_due_at = %s where id = %s", (nxt, sub["id"]))
            return "cooldown"
        items = load_items(conn, sub["id"])
        dg, r = build(conn, sub, items, now, resolver=resolver)
        _remember(conn, sub["id"], dg.baseline_keys, now)
        if dg.empty:
            _log_send(conn, sub["id"], "digest", "empty", since=dg.since, until=dg.until)
            conn.execute("""update digest_subscriptions set next_due_at = %s, last_attempt_at = %s, fail_count = 0, last_error = null
                            where id = %s""", (nxt, now, sub["id"]))
            return "empty"
        box = {"created_at": now, "window_from": dg.since, "window_to": dg.until, "subject": r.subject, "body_text": r.text,
               "body_html": r.html, "messages": list(r.messages), "parts": channels.parts(sub, r), "sent_parts": 0,
               # only what was shown counts as sent; what the size limit left out comes again next time (within the look-back)
               "event_keys": sorted({k for e in r.shown for k in e.keys}), "items": len(r.shown), "dropped": len(r.dropped),
               "bytes": r.bytes}
        conn.execute(
            """insert into digest_outbox (subscription_id, created_at, window_from, window_to, subject, body_text, body_html, messages,
                                          parts, sent_parts, event_keys, items, dropped, bytes)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s)""",
            (sub["id"], now, box["window_from"], box["window_to"], box["subject"], box["body_text"], box["body_html"], box["messages"],
             box["parts"], box["event_keys"], box["items"], box["dropped"], box["bytes"]))
    conn.execute("update digest_subscriptions set next_due_at = %s, last_attempt_at = %s where id = %s", (now + LEASE, now, sub["id"]))
    conn.commit()  # the outbox and the lease are stored before anything goes out

    def sent(i: int) -> None:
        conn.execute("update digest_outbox set sent_parts = greatest(sent_parts, %s) where subscription_id = %s", (i + 1, sub["id"]))
        conn.commit()

    rd = render.Rendered(subject=box["subject"], text=box["body_text"], html=box["body_html"], messages=list(box["messages"] or []))
    if box["sent_parts"] < box["parts"]:
        try:
            channels.deliver(sub, rd, unsubscribe_url=links(sub["id"])["unsubscribe"], client=client, smtp_factory=smtp_factory,
                             start=box["sent_parts"], on_sent=sent)
        except channels.SendError as e:
            return _fail(conn, sub, e, now, nxt, permanent=e.permanent, since=box["window_from"], until=box["window_to"], items=box["items"])
    _remember(conn, sub["id"], list(box["event_keys"] or []), now)
    _log_send(conn, sub["id"], "digest", "sent", since=box["window_from"], until=box["window_to"], items=box["items"],
              dropped=box["dropped"], size=box["bytes"])
    conn.execute("delete from digest_outbox where subscription_id = %s", (sub["id"],))
    conn.execute("""update digest_subscriptions set last_sent_at = %s, last_attempt_at = %s, next_due_at = %s, fail_count = 0,
                    last_error = null where id = %s""", (box["window_to"], now, nxt, sub["id"]))
    return "sent"


def confirmation(sub: dict) -> tuple[str, str, str]:
    """(subject, text, html) of the double opt-in mail."""
    lk = links(sub["id"])
    de = sub["lang"] == "de"
    what = {"daily": ("daily", "täglich"), "twice_daily": ("twice a day", "zweimal täglich"), "weekly": ("weekly", "wöchentlich")}[sub["cadence"]]
    subj = "Bitte bestätigen: Open Company Facts Digest" if de else "Please confirm: Open Company Facts digest"
    lines = ([f"Jemand (hoffentlich Sie) hat den Open Company Facts Digest ({what[1]}) für diese Adresse bestellt.",
              "Wir senden nichts, bevor Sie bestätigen:", lk["confirm"], "",
              "Wenn Sie das nicht waren, ignorieren Sie diese Nachricht; ohne Bestätigung wird die Bestellung nach 14 Tagen gelöscht."]
             if de else
             [f"Someone (hopefully you) subscribed this address to the Open Company Facts digest ({what[0]}).",
              "Nothing is sent before you confirm:", lk["confirm"], "",
              "If this was not you, ignore this message; without confirmation the subscription is deleted after 14 days."])
    text = "\n".join(lines) + "\n"
    body = (f'<p>{html.escape(lines[0])}</p><p>{html.escape(lines[1])}<br><a href="{html.escape(lk["confirm"], quote=True)}">'
            f'{"Digest bestätigen" if de else "Confirm the digest"}</a></p><p style="color:#666">{html.escape(lines[4])}</p>')
    return subj, text, f'<!doctype html><html lang="{sub["lang"]}"><head><meta charset="utf-8"></head><body style="font-family:Arial,Helvetica,sans-serif">{body}</body></html>'


def confirm_sent_to_target_recently(conn, target: str, now: datetime, exclude_id: str | None = None) -> bool:
    """A confirmation (mail or chat code) reached this target within CONFIRM_PER_TARGET (for any subscription; a
    failed attempt does not count: nothing arrived)."""
    return conn.execute(
        """select 1 from digest_sends d join digest_subscriptions s on s.id = d.subscription_id
           where s.target = %s and s.id::text is distinct from %s and d.kind = 'confirm' and d.status = 'sent' and d.at > %s
           limit 1""", (target, exclude_id, now - CONFIRM_PER_TARGET)).fetchone() is not None


def send_confirmation(conn, sub: dict, now: datetime, smtp_factory=None, client=None) -> bool | None:
    """The confirmation of a pending subscription: the double opt-in mail, or for a chat target a message with a 6-digit
    code. Claimed first (confirm_sent_at set where it still has the value read), so two callers (the API's background
    task and the job) never both send it. True: sent; False: failed; None: someone else is sending it."""
    cfg = config()
    code = tokens.new_code() if sub["channel"] != "email" else None
    claimed = conn.execute(
        """update digest_subscriptions set confirm_sent_at = %s, confirm_code_hash = coalesce(%s, confirm_code_hash),
                  confirm_code_expires_at = case when %s::text is null then confirm_code_expires_at else %s end,
                  confirm_attempts = case when %s::text is null then confirm_attempts else 0 end
           where id = %s and status = 'pending' and confirm_sent_at is not distinct from %s returning id""",
        (now, tokens.code_hash(sub["id"], code) if code else None, code, now + CODE_TTL, code, sub["id"], sub.get("confirm_sent_at"))).fetchone()
    conn.commit()
    if not claimed:
        return None
    try:
        if code is None:
            subj, text, body = confirmation(sub)
            channels.send_email(channels.email_message(cfg, sub["target"], subj, text, body, None), cfg, smtp_factory)
            size = len(text) + len(body)
        else:
            msg = channels.code_message(sub["lang"], code, links(sub["id"])["manage"])
            channels.send_chat(sub["channel"], sub["target"], [msg], client, cfg)
            size = len(msg)
    except channels.SendError as e:
        _log_send(conn, sub["id"], "confirm", "failed", error=str(e))
        conn.execute("update digest_subscriptions set last_error = %s where id = %s", (str(e)[:500], sub["id"]))
        return False
    _log_send(conn, sub["id"], "confirm", "sent", size=size)
    conn.execute("update digest_subscriptions set last_error = null where id = %s", (sub["id"],))
    return True


def run(now: datetime | None = None, max_seconds: float = 600, *, client=None, smtp_factory=None, resolver=None) -> dict:
    now = now or datetime.now(UTC)
    started = time.monotonic()
    stats: dict[str, int] = {}
    if not config().enabled:
        log.warning("digest switched off: DIGEST_SECRET (or API_KEY_PEPPER) is not set")
        return {"disabled": 1}
    with connect() as conn:
        # clean-up first: unconfirmed subscriptions, old dedupe keys and logs
        stats["pending_deleted"] = conn.execute("delete from digest_subscriptions where status = 'pending' and created_at < %s",
                                                (now - PENDING_TTL,)).rowcount
        stats["events_pruned"] = conn.execute("delete from digest_sent_events where sent_at < %s", (now - KEEP_EVENTS,)).rowcount
        conn.execute("delete from digest_sends where at < %s", (now - KEEP_SENDS,))
        conn.commit()
        chans = [c for c, on in (("email", config().email_enabled), ("telegram", config().telegram_enabled),
                                 ("slack", True), ("discord", True)) if on]
        for sub in conn.execute(f"select {SUB_COLS} from digest_subscriptions where status = 'pending' and channel = any(%s) "
                                "and confirm_sent_at is null order by created_at limit 200", (chans,)).fetchall():
            if sub["channel"] != "email" and confirm_sent_to_target_recently(conn, sub["target"], now, sub["id"]):
                continue  # one code per chat and day; the subscriber can ask again later (confirm-again)
            ok = send_confirmation(conn, sub, now, smtp_factory, client)
            conn.commit()
            if ok is not None:
                stats["confirm_sent" if ok else "confirm_failed"] = stats.get("confirm_sent" if ok else "confirm_failed", 0) + 1
        while time.monotonic() - started < max_seconds:
            sub = conn.execute(f"""select {SUB_COLS} from digest_subscriptions where status = 'active' and next_due_at <= %s
                                   order by next_due_at limit 1 for update skip locked""", (now,)).fetchone()
            if not sub:
                break
            try:
                outcome = process_one(conn, sub, now, client=client, smtp_factory=smtp_factory, resolver=resolver)
            except Exception as e:  # noqa: BLE001 - one broken subscription must not block the others
                conn.rollback()     # parts already sent stay recorded: they were committed one by one (digest_outbox)
                log.exception("digest %s failed", sub["id"])
                outcome = internal_error(conn, sub["id"], now, e)
            conn.commit()
            stats[outcome] = stats.get(outcome, 0) + 1
    return stats


def internal_error(conn, sub_id: str, now: datetime, e: Exception) -> str:
    """An unexpected error counts as a failure like a refused send: retried after RETRY_AFTER, paused after
    PAUSE_AFTER_FAILURES in a row (a subscription that always breaks the job must not be retried for ever)."""
    r = conn.execute(
        """update digest_subscriptions set fail_count = fail_count + 1, last_attempt_at = %s,
                  last_error = %s,
                  status = case when fail_count + 1 >= %s then 'paused' else status end,
                  next_due_at = case when fail_count + 1 >= %s then null else %s end
           where id = %s returning status""",
        (now, f"internal error ({e.__class__.__name__})", PAUSE_AFTER_FAILURES, PAUSE_AFTER_FAILURES, now + RETRY_AFTER, sub_id)).fetchone()
    if r and r["status"] == "paused":
        log.warning("digest %s paused after %s internal errors", sub_id, PAUSE_AFTER_FAILURES)
        return "paused"
    return "error"


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s digest %(message)s")
    ap = argparse.ArgumentParser(prog="python -m app.digest")
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    r.add_argument("--max-minutes", type=float, default=10)
    p = sp.add_parser("preview")
    p.add_argument("subscription_id")
    p.add_argument("--format", default="text", choices=["text", "html", "slack", "discord", "telegram"])
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(run(max_seconds=a.max_minutes * 60))
        return 0
    with connect() as conn:
        sub = conn.execute(f"select {SUB_COLS} from digest_subscriptions where id::text = %s", (a.subscription_id,)).fetchone()
        if not sub:
            print("no such subscription", file=sys.stderr)
            return 1
        ch = "email" if a.format in ("text", "html") else a.format
        _, rd = build(conn, sub, load_items(conn, sub["id"]), datetime.now(UTC), ch)
    print(rd.html if a.format == "html" else ("\n\n".join(rd.messages) if rd.messages else rd.text))
    return 0
