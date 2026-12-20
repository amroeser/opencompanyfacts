"""AI text of one company as a background job of the API: started by a confirmed click, cancellable, with progress per chapter."""
from __future__ import annotations

import contextvars
import json
import threading

from app.db import connect
from app.qualitative import agents, store

STALE_MIN = 15
_CANCEL: dict[str, threading.Event] = {}


def find_open(conn, company_id: str, profile: str, evidence_hash: str) -> str | None:
    conn.execute("""update qualitative_jobs set status = 'failed', error = 'The server restarted.', updated_at = now()
                    where status in ('queued', 'running') and updated_at < now() - make_interval(mins => %s)""", (STALE_MIN,))
    conn.commit()
    r = conn.execute("select id::text from qualitative_jobs where company_id = %s and profile = %s and evidence_hash = %s and status in ('queued', 'running')", (company_id, profile, evidence_hash)).fetchone()
    return r["id"] if r else None


def start(conn, doc: dict, profile: str, provider: str, model: str | None, budget_usd: float, owner: str | None, byok: dict | None, language: str | None = "de") -> str:
    """The id of the new job, or of the one that already runs for the same evidence and language: two clicks never pay twice."""
    cid, key = doc["company"]["id"], store.profile_key(profile, language)       # German and English runs are separate
    r = None
    if not byok:
        if (have := find_open(conn, cid, key, doc["hash"])):
            return have
    r = conn.execute("""insert into qualitative_jobs (company_id, profile, evidence_hash, provider, budget_usd, private) values (%s, %s, %s, %s, %s, %s)
                        on conflict do nothing returning id::text""", (cid, key, doc["hash"], provider, budget_usd, bool(byok))).fetchone()
    conn.commit()
    if not r:
        return find_open(conn, cid, key, doc["hash"])
    jid = r["id"]
    _CANCEL[jid] = threading.Event()
    # copy_context carries the confirmation of the click into the thread (app.ai.gate)
    threading.Thread(target=contextvars.copy_context().run, args=(_work, jid, doc, profile, provider, model, budget_usd, owner, byok, store.language(language)), daemon=True, name=f"qual-{jid[:8]}").start()
    return jid


def _work(jid: str, doc: dict, profile: str, provider: str, model: str | None, budget_usd: float, owner: str | None, byok: dict | None, language: str = "de") -> None:
    def note(progress: dict, spent: float) -> None:
        try:
            with connect() as c:
                r = c.execute("""update qualitative_jobs set status = 'running', progress = %s::jsonb, cost_usd = %s, updated_at = now() where id = %s returning cancel_requested""", (json.dumps(progress), spent, jid)).fetchone()
                c.commit()
            if r and r["cancel_requested"]:      # also when another API process took the cancel request
                _CANCEL[jid].set()
        except Exception:  # noqa: BLE001 - progress is only information
            pass

    try:
        out = agents.generate(doc, profile, provider=provider, model=model, budget_usd=budget_usd, owner=owner, byok=byok, cancel=_CANCEL[jid], on_progress=note, language=language)
        status, err = out["status"], None
        with connect() as c:
            if out["chapters"] and status == "done" and not byok:       # text paid with a visitor's key is not shown to others
                store.save_ai(c, doc["company"]["id"], store.profile_key(profile, language), doc["hash"], out["model"], out, out["cost_usd"])
            c.execute("update qualitative_jobs set status = %s, result = %s::jsonb, cost_usd = %s, error = %s, updated_at = now() where id = %s", (status, json.dumps(out, ensure_ascii=False), out["cost_usd"], err, jid))
            c.commit()
    except Exception as e:  # noqa: BLE001
        with connect() as c:
            c.execute("update qualitative_jobs set status = 'failed', error = %s, updated_at = now() where id = %s", (f"{e.__class__.__name__}: {getattr(e, 'message', '') or ''}"[:300], jid))
            c.commit()
    finally:
        _CANCEL.pop(jid, None)


def cancel(conn, jid: str) -> bool:
    n = conn.execute("update qualitative_jobs set cancel_requested = true, updated_at = now() where id = %s and status in ('queued', 'running')", (jid,)).rowcount
    conn.commit()
    if jid in _CANCEL:
        _CANCEL[jid].set()
    return bool(n)


def get(conn, jid: str) -> dict | None:
    r = conn.execute("""select id::text, company_id::text, profile, status, progress, result, cost_usd::float as cost_usd, budget_usd::float as budget_usd, error, private, created_at, updated_at
                        from qualitative_jobs where id = %s""", (jid,)).fetchone()
    return dict(r) if r else None
