"""A digest as e-mail (plain text + HTML), Slack, Discord or Telegram text, within the size limit of the channel.

The size limit leaves items out instead of cutting a message: the least important items go first (section weight x
rank), and a line says how many were left out and where to see everything. E-mail stays under DIGEST_MAX_BYTES
(90 KB by default; Gmail clips a message at 102 KB and hides the rest, the unsubscribe link included). Every message
ends with the unsubscribe link.
"""
from __future__ import annotations

import html as _html
import re
from collections import OrderedDict
from dataclasses import dataclass, field

from app.digest.content import SECTIONS, Digest, Event, L

SLACK_MAX_CHARS = 35_000      # Slack cuts a message text at 40,000 characters
DISCORD_MAX_CHARS = 1_900     # per message (limit 2,000)
TELEGRAM_MAX_CHARS = 3_900    # per message (limit 4,096)
CHAT_MAX_MESSAGES = 4         # a digest is at most this many chat messages (webhook rate limits, reading)
CHANNELS = ("email", "slack", "discord", "telegram")
ZWSP = "\N{ZERO WIDTH SPACE}"


@dataclass
class Rendered:
    subject: str
    text: str
    html: str | None = None
    messages: list[str] = field(default_factory=list)  # chat channels: the messages to post, in order
    shown: list[Event] = field(default_factory=list)
    dropped: list[Event] = field(default_factory=list)

    @property
    def bytes(self) -> int:
        if self.html is not None:
            return len(self.html.encode()) + len(self.text.encode())
        return sum(len(m.encode()) for m in self.messages) or len(self.text.encode())


def _when(d, lang: str) -> str:
    return d.strftime("%d.%m.%Y %H:%M") if lang == "de" else d.strftime("%Y-%m-%d %H:%M")


def subject(dg: Digest, n: int) -> str:
    companies = len({e.company_id for e in dg.events if e.company_id})
    day = dg.until.strftime("%d.%m.%Y") if dg.lang == "de" else dg.until.strftime("%Y-%m-%d")
    if dg.lang == "de":
        return f"Open Company Facts Digest: {n} Neuigkeit{'en' if n != 1 else ''}" + (f" zu {companies} Unternehmen" if companies else "") + f" ({day})"
    return f"Open Company Facts digest: {n} new item{'s' if n != 1 else ''}" + (f" for {companies} compan{'ies' if companies != 1 else 'y'}" if companies else "") + f" ({day})"


def _grouped(events: list[Event]) -> list[tuple[str, OrderedDict[str, list[Event]]]]:
    """Sections in display order, inside each the companies in order of their most important event."""
    out = []
    for s in SECTIONS:
        evs = [e for e in events if e.section == s]
        if not evs:
            continue
        groups: OrderedDict[str, list[Event]] = OrderedDict()
        for e in evs:  # already sorted by rank within the section
            groups.setdefault(e.company or "", []).append(e)
        out.append((s, groups))
    return out


def _priority(e: Event) -> float:
    return SECTIONS[e.section][2] * e.rank


# ───────────────────────── formats ─────────────────────────

def _footer_lines(lang: str, unsubscribe_url: str, manage_url: str) -> list[str]:
    return [L(lang, "Data: Open Company Facts, from public filings and the sources named on each page. No AI was used to write this digest.",
                    "Daten: Open Company Facts, aus öffentlichen Veröffentlichungen und den auf jeder Seite genannten Quellen. Dieser Digest wurde ohne KI erstellt."),
            L(lang, f"Change this digest: {manage_url}", f"Digest ändern: {manage_url}"),
            L(lang, f"Unsubscribe: {unsubscribe_url}", f"Abmelden: {unsubscribe_url}")]


def _more_line(dg: Digest, dropped: int, web_url: str) -> str | None:
    if not dropped:
        return None
    return L(dg.lang, f"{dropped} more item{'s' if dropped != 1 else ''} did not fit into this message: {web_url}/watchlist",
                      f"{dropped} weitere Einträge passten nicht in diese Nachricht: {web_url}/watchlist")


def text_body(dg: Digest, events: list[Event], dropped: int, unsubscribe_url: str, manage_url: str, web_url: str) -> str:
    lang = dg.lang
    out = [subject(dg, len(events)), f"{_when(dg.since, lang)} – {_when(dg.until, lang)} UTC", ""]
    for s, groups in _grouped(events):
        title = SECTIONS[s][1] if lang == "de" else SECTIONS[s][0]
        out += [f"== {title} ==", ""]
        for company, evs in groups.items():
            if company:
                out.append(company)
            for e in evs:
                out.append(f"  - {e.headline}")
                out += [f"    {ln}" for ln in e.lines]
                if e.url:
                    out.append(f"    {e.url}")
            out.append("")
    more = _more_line(dg, dropped, web_url)
    out += [n for n in [*dg.notes, more] if n]
    out += ["", "--", *_footer_lines(lang, unsubscribe_url, manage_url)]
    return "\n".join(out).strip() + "\n"


def html_body(dg: Digest, events: list[Event], dropped: int, unsubscribe_url: str, manage_url: str, web_url: str) -> str:
    lang, e_ = dg.lang, _html.escape
    parts = [f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
             f"<title>{e_(subject(dg, len(events)))}</title></head>"
             '<body style="margin:0;padding:16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.45;color:#1a1a1a;background:#ffffff">'
             '<div style="max-width:680px;margin:0 auto">'
             f'<h1 style="font-size:20px;margin:0 0 4px">{e_(subject(dg, len(events)))}</h1>'
             f'<p style="margin:0 0 16px;color:#555">{e_(_when(dg.since, lang))} – {e_(_when(dg.until, lang))} UTC</p>']
    for s, groups in _grouped(events):
        title = SECTIONS[s][1] if lang == "de" else SECTIONS[s][0]
        parts.append(f'<h2 style="font-size:16px;margin:20px 0 8px;border-bottom:1px solid #ddd;padding-bottom:4px">{e_(title)}</h2>')
        for company, evs in groups.items():
            if company:
                parts.append(f'<h3 style="font-size:14px;margin:12px 0 4px">{e_(company)}</h3>')
            parts.append('<ul style="margin:0 0 8px;padding-left:20px">')
            for ev in evs:
                head = f'<a href="{e_(ev.url, quote=True)}" style="color:#0b57d0">{e_(ev.headline)}</a>' if ev.url else e_(ev.headline)
                sub = "".join(f'<br><span style="color:#555">{e_(ln)}</span>' for ln in ev.lines)
                parts.append(f'<li style="margin:0 0 6px">{head}{sub}</li>')
            parts.append("</ul>")
    notes = [n for n in [*dg.notes, _more_line(dg, dropped, web_url)] if n]
    if notes:
        parts.append('<p style="color:#555">' + "<br>".join(e_(n) for n in notes) + "</p>")
    ft = _footer_lines(lang, unsubscribe_url, manage_url)
    parts.append('<hr style="border:0;border-top:1px solid #ddd;margin:24px 0 8px">'
                 f'<p style="font-size:12px;color:#666">{e_(ft[0])}<br>'
                 f'<a href="{e_(manage_url, quote=True)}" style="color:#666">{e_(L(lang, "Change this digest", "Digest ändern"))}</a> · '
                 f'<a href="{e_(unsubscribe_url, quote=True)}" style="color:#666">{e_(L(lang, "Unsubscribe", "Abmelden"))}</a></p>'
                 "</div></body></html>")
    return "".join(parts)


def _slack_esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _discord_esc(s: str) -> str:
    for ch in "\\*_~`|>[]":
        s = s.replace(ch, "\\" + ch)
    return s.replace("@", "@" + ZWSP)  # no pings


def _tg_esc(s: str) -> str:
    return _html.escape(s, quote=False)


def chat_lines(dg: Digest, events: list[Event], dropped: int, channel: str, unsubscribe_url: str, manage_url: str, web_url: str) -> list[str]:
    lang = dg.lang
    if channel == "slack":
        esc, bold = _slack_esc, (lambda s: f"*{s}*")
        link = lambda text, url: f"<{url}|{_slack_esc(text)}>"  # noqa: E731
    elif channel == "discord":
        esc, bold = _discord_esc, (lambda s: f"**{s}**")
        link = lambda text, url: f"[{_discord_esc(text)}](<{url}>)"  # noqa: E731
    else:
        esc, bold = _tg_esc, (lambda s: f"<b>{s}</b>")
        link = lambda text, url: f'<a href="{_html.escape(url, quote=True)}">{_tg_esc(text)}</a>'  # noqa: E731
    out = [bold(esc(subject(dg, len(events))))]
    for s, groups in _grouped(events):
        out += ["", bold(esc(SECTIONS[s][1] if lang == "de" else SECTIONS[s][0]))]
        for company, evs in groups.items():
            for ev in evs:
                head = link(ev.headline, ev.url) if ev.url else esc(ev.headline)
                out.append(f"• {bold(esc(company)) + ': ' if company else ''}{head}")
                out += [f"   {esc(ln)}" for ln in ev.lines]
    notes = [n for n in [*dg.notes, _more_line(dg, dropped, web_url)] if n]
    if notes:
        out += ["", *[esc(n) for n in notes]]
    out += ["", f"{link(L(lang, 'Change this digest', 'Digest ändern'), manage_url)} · {link(L(lang, 'Unsubscribe', 'Abmelden'), unsubscribe_url)}"]
    return out


_TAG = re.compile(r"<(/?)([a-zA-Z]+)[^>]*>|&[#a-zA-Z0-9]+;")


def cut_html(s: str, limit: int) -> str:
    """s cut to at most limit characters with "…", never inside a tag or an entity, and every tag left open closed again
    (Telegram refuses a message whose HTML does not parse)."""
    if len(s) <= limit:
        return s
    out: list[str] = []
    stack: list[str] = []
    n, pos = 0, 0

    def room(extra: int) -> bool:
        return n + extra + 1 + sum(len(t) + 3 for t in stack) <= limit   # 1: the ellipsis, +3: "</" and ">"

    for m in [*_TAG.finditer(s), None]:
        text = s[pos:m.start() if m else len(s)]
        for ch in text:
            if not room(1):
                return "".join(out) + "…" + "".join(f"</{t}>" for t in reversed(stack))
            out.append(ch)
            n += 1
        if m is None:
            break
        tok = m.group(0)
        if m.group(2):                                  # a tag
            name = m.group(2).lower()
            if m.group(1):                              # closing
                if stack and stack[-1] == name:
                    stack.pop()
                out.append(tok)
                n += len(tok)
            else:
                if not room(len(tok) + len(name) + 3):
                    return "".join(out) + "…" + "".join(f"</{t}>" for t in reversed(stack))
                stack.append(name)
                out.append(tok)
                n += len(tok)
        else:                                           # an entity counts as a whole
            if not room(len(tok)):
                return "".join(out) + "…" + "".join(f"</{t}>" for t in reversed(stack))
            out.append(tok)
            n += len(tok)
        pos = m.end()
    return "".join(out)


def _cut_plain(s: str, limit: int) -> str:
    return s if len(s) <= limit else s[: limit - 1] + "…"


def pack(lines: list[str], limit: int, cut=_cut_plain) -> list[str]:
    """Lines into messages of at most `limit` characters, breaking only between lines (an over-long line is cut with
    `cut`: Telegram's HTML lines with cut_html, which keeps the markup valid)."""
    msgs, cur = [], ""
    for ln in lines:
        ln = cut(ln, limit)
        if cur and len(cur) + 1 + len(ln) > limit:
            msgs.append(cur)
            cur = ln
        else:
            cur = f"{cur}\n{ln}" if cur else ln
    if cur.strip():
        msgs.append(cur)
    return msgs


# ───────────────────────── size limit ─────────────────────────

def _build(dg: Digest, channel: str, events: list[Event], dropped: int, unsubscribe_url: str, manage_url: str, web_url: str) -> Rendered:
    subj = subject(dg, len(events))
    text = text_body(dg, events, dropped, unsubscribe_url, manage_url, web_url)
    if channel == "email":
        return Rendered(subj, text, html_body(dg, events, dropped, unsubscribe_url, manage_url, web_url))
    lines = chat_lines(dg, events, dropped, channel, unsubscribe_url, manage_url, web_url)
    limit = {"slack": SLACK_MAX_CHARS, "discord": DISCORD_MAX_CHARS, "telegram": TELEGRAM_MAX_CHARS}[channel]
    return Rendered(subj, text, None, pack(lines, limit, cut_html if channel == "telegram" else _cut_plain))


def _fits(r: Rendered, channel: str, max_bytes: int) -> bool:
    if channel == "email":
        return len(r.html.encode()) <= max_bytes and len(r.text.encode()) <= max_bytes
    if channel == "slack":
        return len(r.messages) <= 1
    return len(r.messages) <= CHAT_MAX_MESSAGES


def render(dg: Digest, channel: str, *, unsubscribe_url: str, manage_url: str, web_url: str, max_bytes: int = 90_000) -> Rendered:
    """The largest set of the most important events that fits the channel (binary search over the count)."""
    if channel not in CHANNELS:
        raise ValueError(f"unknown channel {channel!r}")
    ranked = sorted(dg.events, key=lambda e: -_priority(e))
    order = {id(e): i for i, e in enumerate(dg.events)}

    def build(k: int) -> Rendered:
        keep = sorted(ranked[:k], key=lambda e: order[id(e)])
        r = _build(dg, channel, keep, len(ranked) - k, unsubscribe_url, manage_url, web_url)
        r.shown, r.dropped = keep, ranked[k:]
        return r

    full = build(len(ranked))
    if _fits(full, channel, max_bytes):
        return full
    lo, hi = 0, len(ranked)  # build(lo) fits (an empty digest always does), build(hi) does not
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if _fits(build(mid), channel, max_bytes):
            lo = mid
        else:
            hi = mid
    return build(lo)
