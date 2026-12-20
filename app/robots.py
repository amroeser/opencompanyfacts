"""robots.txt per RFC 9309 (Robots Exclusion Protocol).

Python's urllib.robotparser applies the *first* matching rule and has no wildcards, so a file that starts
with `Allow: /` and later says `Disallow: /fileadmin` reads as "everything allowed", and
`Allow: /fileadmin/*.pdf` is never understood. RFC 9309 asks for the *longest* matching rule
(Allow wins a tie), `*` and `$` in patterns, and the group of the most specific user agent.

Fetch status (RFC 9309 section 2.3.1): 2xx -> parse; 4xx other than 429 -> "unavailable": the crawler may
access everything; 429, 5xx or no connection -> "unreachable": assume complete disallow.
A 4xx on robots.txt is no licence to get past bot protection: such hosts answer the document request
itself with 403 and the download fails like any other.
"""
from __future__ import annotations

import re
import urllib.parse

ALLOW_ALL = "ALLOW_ALL"
DISALLOW_ALL = "User-agent: *\nDisallow: /"


def text_for_status(status: int | None, body: str = "") -> str:
    """The robots.txt text to apply for an HTTP status (None = no connection)."""
    if status is not None and 200 <= status < 300:
        return body
    if status is not None and 400 <= status < 500 and status != 429:
        return ALLOW_ALL
    return DISALLOW_ALL


def _groups(text: str) -> list[tuple[list[str], list[tuple[bool, str]]]]:
    groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
    agents: list[str] = []
    rules: list[tuple[bool, str]] = []
    in_rules = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, val = (s.strip() for s in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:  # a user-agent line after rules starts a new group
                groups.append((agents, rules))
                agents, rules, in_rules = [], [], False
            agents.append(val.lower())
        elif key in ("allow", "disallow"):
            in_rules = True
            if agents and val:  # an empty Disallow allows everything: no rule
                rules.append((key == "allow", val))
    if agents:
        groups.append((agents, rules))
    return groups


def rules_for(text: str, user_agent: str) -> list[tuple[bool, str]]:
    """Rules of every group naming our product token; else those of the '*' groups."""
    token = user_agent.split("/", 1)[0].strip().lower()
    groups = _groups(text)
    mine = [r for agents, rules in groups if token in agents for r in rules]
    if mine:
        return mine
    return [r for agents, rules in groups if "*" in agents for r in rules]


def crawl_delay(text: str, user_agent: str) -> float | None:
    """Crawl-delay of our group (else the '*' group). Not part of RFC 9309, but a stated wish we follow."""
    if text in (ALLOW_ALL, DISALLOW_ALL):
        return None
    token = user_agent.split("/", 1)[0].strip().lower()
    delays: dict[str, float] = {}
    agents: list[str] = []
    in_rules = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, val = (s.strip() for s in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(val.lower())
        else:
            in_rules = True
            if key == "crawl-delay":
                try:
                    for a in agents:
                        delays[a] = float(val)
                except ValueError:
                    pass
    return delays.get(token, delays.get("*"))


def _matches(pattern: str, path: str) -> bool:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in body) + ("$" if anchored else "")
    return re.match(regex, path) is not None


def _norm(s: str) -> str:
    return urllib.parse.unquote(s)


def can_fetch(text: str, user_agent: str, url: str) -> bool:
    if text == ALLOW_ALL:
        return True
    parts = urllib.parse.urlsplit(url)
    path = _norm((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
    if path == "/robots.txt":
        return True
    best: tuple[bool, int] | None = None
    for allow, pattern in rules_for(text, user_agent):
        if _matches(_norm(pattern), path):
            length = len(pattern)
            if best is None or length > best[1] or (length == best[1] and allow):
                best = (allow, length)
    return True if best is None else best[0]
