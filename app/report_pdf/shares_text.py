"""Number of shares from the sentence in the annual report that divides the share capital into shares. One clear number or none."""
from __future__ import annotations

import re
from collections import Counter

N = r"(\d{1,3}(?:[.,\s]\d{3}){1,3})"
WORD = r"(?:St(?:ü|u)ckaktien|Namensaktien|Inhaberaktien|Aktien|no[- ]par|bearer shares|registered shares|ordinary shares|individual shares|shares|share certificates)"
TOTAL = re.compile(r"(?:eingeteilt in|unterteilt in|zerf(?:ä|a)llt in|besteht aus|setzt sich (?:zusammen )?aus|divided into|composed of|consists of|consisted of|comprised of|made up of)"
                   r"(?: insgesamt| a total of| total)?\s+" + N + r"[^.;0-9]{0,70}?" + WORD, re.I)
PREF = re.compile(N + r"[^.;0-9]{0,60}?(?:Vorzugsaktien|Vorz(?:ü|u)ge|preferred shares|preference shares|non-voting)", re.I)
COMMON = re.compile(N + r"[^.;0-9]{0,60}?(?:Stammaktien|common shares|ordinary shares|voting shares)", re.I)


def _num(s: str) -> int:
    return int(re.sub(r"\D", "", s))


def counts(text: str) -> list[int]:
    """Share counts named in the text as the division of the share capital. Pure."""
    out = []
    for sent in re.split(r"(?<=[a-zäöüß)])\.\s+(?=[A-ZÄÖÜ])", re.sub(r"\s+", " ", text)):
        m = TOTAL.search(sent)
        if not m:
            continue
        n = _num(m.group(1))
        p, c = PREF.search(sent), COMMON.search(sent)
        if p and c and _num(p.group(1)) != _num(c.group(1)):
            a, b = _num(p.group(1)), _num(c.group(1))
            n = a + b if n in (a, b) else n        # "54 common and 48 preferred" or "102, of which ..."
        elif re.search(r"Vorzugs|preferred|preference", sent, re.I):
            continue                                # two classes, one number: not clear
        if 500_000 <= n <= 20_000_000_000:
            out.append(n)
    return out


def read(conn, cid: str, base: int) -> dict | None:
    """{count, filing_id, page}: the number most sentences of the base year's annual report agree on; None when they do not."""
    rows = conn.execute("""select c.content, c.page_from, c.filing_id::text as fid from filing_chunks c join filings f on f.id = c.filing_id
                           join filing_types t on t.id = f.filing_type_id where c.company_id = %s and t.code = 'AR' and f.fiscal_year = %s and f.withdrawn_at is null
                             and (c.content ilike any(array['%%eingeteilt in%%', '%%unterteilt in%%', '%%divided into%%', '%%composed of%%', '%%consists of%%', '%%consisted of%%',
                                  '%%besteht aus%%', '%%setzt sich%%', '%%made up of%%', '%%zerf_llt in%%']))
                             and (c.content ilike '%%Aktien%%' or c.content ilike '%%shares%%') limit 120""", (cid, base)).fetchall()
    seen: Counter = Counter()
    where: dict[int, tuple] = {}
    for r in rows:
        for n in set(counts(r["content"])):
            seen[n] += 1
            where.setdefault(n, (r["fid"], r["page_from"]))
    top = seen.most_common(2)
    if not top or (len(top) == 2 and top[1][1] == top[0][1]):
        return None
    n = top[0][0]
    return {"count": n, "filing_id": where[n][0], "page": where[n][1]}
