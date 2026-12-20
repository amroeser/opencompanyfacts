"""Bank supervision metrics: capital, leverage, credit quality and size, from two public supervisory sources.

    .venv/bin/python -m app.banks eba            # EBA EU-wide transparency exercise (latest), ~120 EU banks
    .venv/bin/python -m app.banks fdic           # FDIC call reports, insured US banks with assets >= USD 10 bn
    .venv/bin/python -m app.banks all

Sources and terms
- EBA EU-wide transparency exercise, full database (tr_oth.csv, tr_cre.csv, TR_Metadata.xlsx):
  https://www.eba.europa.eu/risk-and-data-analysis/risk-analysis/eu-wide-transparency-exercise
  EBA legal notice: "Reproduction of all EBA material on this site is authorised, provided the source is acknowledged".
  robots.txt asks for a 10 s crawl delay; we fetch four files at most once per run with that pause.
  Values are consolidated, per bank (LEI) and quarter; amounts in EUR million.
- FDIC BankFind Suite API (https://api.fdic.gov/banks), call report data of FDIC-insured banks, public US
  government data. Values are for the insured bank (not the consolidated holding company); amounts in USD thousand.

Liquidity ratios (LCR, NSFR) are not part of either dataset and are not filled.

Companies are linked by LEI (EBA) or by the name of the bank's top holding company (FDIC, `match_method =
'holding_name'`, only when exactly one listed US company matches the normalised name).
"""
from __future__ import annotations

import csv
import re
import sys
import time
from datetime import date
from pathlib import Path

import httpx

from app.db import connect

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "data" / "banks"
EBA_PAGE = "https://www.eba.europa.eu/risk-and-data-analysis/risk-analysis/eu-wide-transparency-exercise"
EBA_FALLBACK = "https://www.eba.europa.eu/assets/TE2025/Full_database/883401/"
EBA_DELAY_S = 10  # robots.txt Crawl-delay
FDIC_API = "https://api.fdic.gov/banks"
FDIC_MIN_ASSETS_K = 10_000_000  # USD 10 bn, in thousands
FDIC_QUARTERS = 8

# EBA item codes (tr_oth.csv). Ratios are fractions; amounts EUR million.
EBA_ITEMS = {
    "2520140": ("cet1_ratio", "ratio"),
    "2520141": ("tier1_ratio", "ratio"),
    "2520142": ("total_capital_ratio", "ratio"),
    "2520146": ("cet1_ratio_fully_loaded", "ratio"),
    "2520905": ("leverage_ratio", "ratio"),
    "2520138": ("rwa", "eur_m"),
    "2520102": ("cet1_capital", "eur_m"),
    "2520101": ("own_funds", "eur_m"),
    "2521010": ("total_assets", "eur_m"),
}
EBA_LOANS_ITEM = "2520603"  # tr_cre.csv, sheet NPE: gross carrying amount of loans and advances
# FDIC financials fields: percentages (converted to fractions) and USD thousand amounts
FDIC_FIELDS = {
    "RBCT1CER": ("cet1_ratio", "ratio"),
    "RBC1RWAJ": ("tier1_ratio", "ratio"),
    "RBCRWAJ": ("total_capital_ratio", "ratio"),
    "RBC1AAJ": ("leverage_ratio", "ratio"),
    "NCLNLSR": ("npl_ratio", "ratio"),
    "RWAJT": ("rwa", "usd_k"),
    "ASSET": ("total_assets", "usd_k"),
    "EQ": ("total_equity", "usd_k"),
}
LICENCES = {  # (English, German): resolved per request with app.i18n.pick
    "eba": ("EBA EU-wide transparency exercise; reproduction authorised provided the source is acknowledged",
            "EBA EU-weiter Transparenzbericht; Wiedergabe mit Quellenangabe gestattet"),
    "fdic": ("FDIC BankFind Suite (call reports), public US government data",
             "FDIC BankFind Suite (Call Reports), öffentliche Daten der US-Regierung"),
}

_SUFFIX = re.compile(
    r"\b(the|inc|incorporated|corp|corporation|co|company|companies|ltd|limited|plc|ag|se|sa|nv|n\.v|spa|s\.p\.a|"
    r"group|holdings?|bancorp(?:oration)?|financial|services|& ?co)\b\.?", re.I)


_ABBREV = ((r"\bbcorp\b", "bancorp"), (r"\bfinl\b", "financial"), (r"\bny\b", "new york"), (r"\bu s\b", "us"),
           (r"\bbk\b", "bank"), (r"\bnatl\b", "national"), (r"\bsvcs\b", "services"))


def norm_name(name: str) -> str:
    """Lower-case name without legal-form words and punctuation, for matching ("JPMORGAN CHASE&CO" -> "jpmorgan chase").

    Also drops EDGAR state tags ("WELLS FARGO & COMPANY/MN", "KEYCORP /NEW/") and expands FDIC abbreviations
    ("FIFTH THIRD BCORP", "PNC FINL SERVICES GROUP")."""
    s = re.sub(r"\s*[\\/][a-z]{2,4}[\\/]?\s*$", "", name.lower().strip()).replace("&", " ").replace("-", " ")
    for pat, rep in _ABBREV:
        s = re.sub(pat, rep, s)
    full = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", s)).strip()
    short = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", _SUFFIX.sub(" ", s))).strip()
    return short if len(short) >= 3 else full  # "U S BCORP" stays "us bancorp" instead of the ambiguous "us"


def valid_lei(lei: str | None) -> bool:
    """ISO 17442: 20 characters, letters A-Z = 10..35, the whole number mod 97 is 1. A masked LEI
    ("XXXXXXXXXXXXXXXXXXXX", an anonymised bank in the EBA file) fails the check digits."""
    s = (lei or "").strip().upper()
    if not re.fullmatch(r"[0-9A-Z]{18}[0-9]{2}", s):
        return False
    return int("".join(str(int(c, 36)) for c in s)) % 97 == 1


def masked_id(entity_id: str | None) -> bool:
    """A masked identifier: one character repeated ("XXXXXXXXXXXXXXXXXXXX") or nothing alphanumeric. EBA group codes
    that are not LEIs ("FR969500TJ5KRTCJQWXH", Groupe Crédit Agricole) are real and stay."""
    s = re.sub(r"[^0-9A-Za-z]", "", entity_id or "")
    return len(set(s.upper())) <= 1


def fix_mojibake(s: str) -> str:
    """UTF-8 read as cp1252/latin-1 ("CoÃ¶peratieve" -> "Coöperatieve"): kept only when the round trip decodes cleanly,
    so correct text ("Société", "SÃO") stays as it is."""
    if not re.search(r"[\u00c2-\u00c3\u00e2][\u0080-\u00bf\u0152-\u203a]", s):
        return s
    for enc in ("cp1252", "latin-1"):
        try:
            return s.encode(enc).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return s


def clean_bank_name(name: str | None) -> str | None:
    """Display name from a supervisory file: mojibake repaired, footnote markers ("(1)", "*") and dangling dashes dropped.
    None for a masked placeholder (one character repeated, or no letter at all): the caller falls back to the LEI's name."""
    if not name:
        return None
    s = fix_mojibake(str(name)).strip()
    s = re.sub(r"(?:\s*(?:\(\d{1,2}\)|\[\d{1,2}\]|\*))+\s*$", "", s)        # footnote markers at the end
    s = re.sub(r"[\s\-\u2013\u2014,;:]+$", "", s)                            # "- Girozentrale -"
    s = re.sub(r"\s+", " ", s).strip()
    letters = re.sub(r"[^A-Za-z\u00c0-\u024f]", "", s)
    if not letters or len(set(letters.lower())) == 1:
        return None
    return s


def gleif_names(leis: list[str]) -> dict[str, str]:
    """Legal names from GLEIF (CC0) for LEIs whose file name was a placeholder. Empty on any network failure."""
    out: dict[str, str] = {}
    leis = [x for x in leis if valid_lei(x)]
    if not leis:
        return out
    try:
        with httpx.Client(headers={"User-Agent": _ua()}, timeout=60) as client:
            for i in range(0, len(leis), 200):
                r = client.get("https://api.gleif.org/api/v1/lei-records",
                               params={"filter[lei]": ",".join(leis[i:i + 200]), "page[size]": 200})
                if r.status_code != 200:
                    continue
                for rec in r.json().get("data", []):
                    name = ((rec.get("attributes") or {}).get("entity") or {}).get("legalName", {}).get("name")
                    if name:
                        out[rec["id"]] = clean_bank_name(name) or name
    except httpx.HTTPError:
        pass
    return out


def bad_names(conn) -> list[dict]:
    """Stored bank rows whose name is masked, garbled or carries footnote marks (app.guards)."""
    out = []
    for r in conn.execute("select distinct source, entity_id, entity_name from bank_metrics").fetchall():
        if masked_id(r["entity_id"]) or clean_bank_name(r["entity_name"]) != r["entity_name"]:
            out.append(dict(r))
    return out


def repair_names(conn, online: bool = True) -> str:
    """Masked banks removed; other names cleaned, a placeholder replaced by the linked company's or GLEIF's legal name."""
    bad = bad_names(conn)
    masked = sorted({r["entity_id"] for r in bad if masked_id(r["entity_id"])})
    if masked:
        conn.execute("delete from bank_metrics where entity_id = any(%s)", (masked,))
    fixed = 0
    rest = [r for r in bad if r["entity_id"] not in masked]
    fallback = {r["lei"]: r["name"] for r in conn.execute(
        "select lei, name from companies where lei = any(%s) and merged_into_id is null",
        ([r["entity_id"] for r in rest],)).fetchall()}
    missing = [r["entity_id"] for r in rest if not clean_bank_name(r["entity_name"]) and r["entity_id"] not in fallback]
    if online and missing:
        fallback.update(gleif_names(missing))
    for r in rest:
        name = clean_bank_name(r["entity_name"]) or fallback.get(r["entity_id"]) or r["entity_id"]
        fixed += conn.execute("update bank_metrics set entity_name = %s where source = %s and entity_id = %s and entity_name = %s",
                              (name, r["source"], r["entity_id"], r["entity_name"])).rowcount
    return f"{len(masked)} masked banks removed, {fixed} rows renamed"


def ref_date(period: str) -> date:
    """EBA period 'YYYYMM' or FDIC 'YYYYMMDD' -> last day of that month."""
    y, m = int(period[:4]), int(period[4:6])
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


def _ua() -> str:
    from app.core.source_keys import get_key
    contact = get_key("SEC_USER_AGENT")  # the operator's declared contact, reused for all public sources
    return f"opencompanyfacts/0.1 ({contact})" if contact else "opencompanyfacts/0.1 (self-hosted research instance)"


# ───────────────────────── EBA ─────────────────────────

def eba_base(client: httpx.Client) -> str:
    """Folder of the latest full database, read from the exercise page; falls back to the 2025 exercise."""
    try:
        html = client.get(EBA_PAGE).text
        m = re.search(r'href="(https://www\.eba\.europa\.eu/assets/[^"]+/)tr_oth\.csv"', html)
        if m:
            return m.group(1)
    except httpx.HTTPError:
        pass
    return EBA_FALLBACK


def eba_fetch(refresh: bool = False) -> tuple[str, Path]:
    folder = CACHE / "eba"
    folder.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": _ua()}, timeout=600, follow_redirects=True) as client:
        base = eba_base(client)
        for f in ("tr_oth.csv", "tr_cre.csv", "TR_Metadata.xlsx"):
            p = folder / f
            if p.exists() and not refresh:
                continue
            time.sleep(EBA_DELAY_S)
            r = client.get(base + f)
            r.raise_for_status()
            p.write_bytes(r.content)
            print(f"  fetched {f} ({len(r.content) / 1e6:.1f} MB)")
    return base, folder


def eba_names(folder: Path) -> dict[str, str]:
    import openpyxl
    wb = openpyxl.load_workbook(folder / "TR_Metadata.xlsx", read_only=True)
    names = {}
    for title in ("List of Institutions", "Other banks"):
        if title not in wb.sheetnames:
            continue
        for row in wb[title].iter_rows(values_only=True):
            if row and isinstance(row[2], str) and len(row[2]) == 20 and not masked_id(row[2]):
                name = clean_bank_name(row[3] if row[3] is not None else None)
                if name:
                    names[row[2]] = name
    return names


def parse_eba_oth(lines) -> list[tuple[str, date, str, float, str]]:
    """(lei, ref_date, metric, value, unit) for the capital, leverage and size items (pure, tested)."""
    out = []
    for r in csv.DictReader(lines):
        spec = EBA_ITEMS.get(r["Item"])
        if not spec:
            continue
        try:
            v = float(r["Amount"])
        except ValueError:
            continue
        out.append((r["LEI_Code"], ref_date(r["Period"]), spec[0], v, spec[1]))
    return out


def parse_eba_npl(lines) -> list[tuple[str, date, str, float, str]]:
    """NPL ratio = non-performing / total gross loans and advances (sheet NPE, item 2520603, all other dims 0)."""
    tot: dict[tuple[str, str], float] = {}
    npe: dict[tuple[str, str], float] = {}
    for r in csv.DictReader(lines):
        if r.get("Sheet") != "NPE" or r["Item"] != EBA_LOANS_ITEM:
            continue
        if any(r.get(k, "0") != "0" for k in ("Portfolio", "Country", "Exposure", "Status", "NACE_codes")):
            continue
        key = (r["LEI_Code"], r["Period"])
        if r["Perf_Status"] == "0":
            tot[key] = float(r["Amount"])
        elif r["Perf_Status"] == "2":
            npe[key] = float(r["Amount"])
    out = []
    for key, t in tot.items():
        if t > 0 and key in npe:
            out.append((key[0], ref_date(key[1]), "npl_ratio", npe[key] / t, "ratio"))
            out.append((key[0], ref_date(key[1]), "gross_loans", t, "eur_m"))
    return out


def run_eba(refresh: bool = False) -> int:
    base, folder = eba_fetch(refresh)
    names = eba_names(folder)
    with (folder / "tr_oth.csv").open(encoding="utf-8", errors="replace") as f:
        rows = parse_eba_oth(f)
    with (folder / "tr_cre.csv").open(encoding="utf-8", errors="replace") as f:
        rows += parse_eba_npl(f)
    masked = {r[0] for r in rows if masked_id(r[0])}
    rows = [r for r in rows if r[0] not in masked]          # an anonymised bank: no name, no LEI, nothing to show
    with connect() as conn:
        leis = sorted({r[0] for r in rows})
        companies = {r["lei"]: r["id"] for r in conn.execute(
            "select lei, id from companies where lei = any(%s) and merged_into_id is null", (leis,)).fetchall()}
        unnamed = [x for x in leis if x not in names]
        if unnamed:
            names.update({r["lei"]: r["name"] for r in conn.execute(
                "select lei, name from companies where lei = any(%s) and merged_into_id is null", (unnamed,)).fetchall()})
            names.update(gleif_names([x for x in unnamed if x not in names]))
        if masked:
            conn.execute("delete from bank_metrics where source = 'eba' and entity_id = any(%s)", (sorted(masked),))
        with conn.cursor() as cur:
            cur.executemany(
                """insert into bank_metrics (source, entity_id, entity_name, lei, company_id, match_method, ref_date, metric,
                                             value, unit, source_url)
                   values ('eba', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (source, entity_id, ref_date, metric) do update set value = excluded.value,
                     entity_name = excluded.entity_name, company_id = excluded.company_id,
                     match_method = excluded.match_method, source_url = excluded.source_url, fetched_at = now()""",
                [(lei, names.get(lei, lei), lei, companies.get(lei), "lei" if lei in companies else None, d, m, v, u,
                  base + ("tr_cre.csv" if m in ("npl_ratio", "gross_loans") else "tr_oth.csv"))
                 for lei, d, m, v, u in rows])
        conn.commit()
    print(f"EBA: {len(rows)} values for {len(leis)} banks, {len(companies)} linked to companies by LEI ({base})")
    return len(rows)


# ───────────────────────── FDIC ─────────────────────────

def fdic_get(client: httpx.Client, path: str, params: dict) -> dict:
    for attempt in range(4):
        r = client.get(f"{FDIC_API}/{path}", params=params)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt)
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()
    return {}


def match_holding(holding: str, us_companies: dict[str, list[tuple[str, str]]]) -> str | None:
    """Company id when exactly one US company has the same normalised name as the holding company (pure, tested)."""
    hits = us_companies.get(norm_name(holding or ""), [])
    if len(hits) != 1:
        return None
    # the business words the normalising dropped must be in the company's name too: "Apple Financial Holdings" is a bank
    # holding company, not Apple Inc.; "PNC FINL SERVICES GROUP" still meets "PNC Financial Services Group"
    return hits[0][0] if _business(holding) <= _business(hits[0][1]) else None


_BUSINESS = re.compile(r"\b(holdings?|bancorp(?:oration)?|financial|services|group)\b")


def _business(name: str) -> set[str]:
    s = (name or "").lower()
    for pat, rep in _ABBREV:
        s = re.sub(pat, rep, s)
    return {"holding" if w.startswith("holding") else "bancorp" if w.startswith("bancorp") else w for w in _BUSINESS.findall(s)}


def run_fdic() -> int:
    with httpx.Client(headers={"User-Agent": _ua()}, timeout=120) as client:
        inst = fdic_get(client, "institutions", {
            "filters": f"ACTIVE:1 AND ASSET:[{FDIC_MIN_ASSETS_K} TO *]", "limit": 1000,
            "fields": "CERT,NAME,FED_RSSD,RSSDHCR,NAMEHCR,ASSET"})["data"]
        banks = [i["data"] for i in inst]
        with connect() as conn:
            us = {}
            # SEC registrants (US holding companies and foreign parents such as TD, BMO, HSBC file with the SEC)
            for r in conn.execute("""select id::text, name from companies where merged_into_id is null
                                     and cik is not null""").fetchall():
                us.setdefault(norm_name(r["name"]), []).append((r["id"], r["name"]))
            n = 0
            for b in banks:
                time.sleep(0.25)
                fin = fdic_get(client, "financials", {
                    "filters": f"CERT:{b['CERT']}", "fields": "REPDTE," + ",".join(FDIC_FIELDS),
                    "sort_by": "REPDTE", "sort_order": "DESC", "limit": FDIC_QUARTERS})["data"]
                cid = match_holding(b.get("NAMEHCR") or b["NAME"], us)
                url = f"{FDIC_API}/financials?filters=CERT:{b['CERT']}"
                rows = []
                for q in fin:
                    d = q["data"]
                    for field, (metric, unit) in FDIC_FIELDS.items():
                        v = d.get(field)
                        if v is None:
                            continue
                        rows.append((str(b["CERT"]), clean_bank_name(b["NAME"]) or b["NAME"], b.get("FED_RSSD"), b.get("RSSDHCR"), b.get("NAMEHCR"),
                                     cid, "holding_name" if cid else None, ref_date(d["REPDTE"]), metric,
                                     float(v) / 100 if unit == "ratio" else float(v), unit, url))
                with conn.cursor() as cur:
                    cur.executemany(
                        """insert into bank_metrics (source, entity_id, entity_name, rssd, holding_rssd, holding_name, company_id,
                                                     match_method, ref_date, metric, value, unit, source_url)
                           values ('fdic', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                           on conflict (source, entity_id, ref_date, metric) do update set value = excluded.value,
                             company_id = excluded.company_id, match_method = excluded.match_method,
                             holding_name = excluded.holding_name, fetched_at = now()""", rows)
                conn.commit()
                n += len(rows)
    print(f"FDIC: {n} values for {len(banks)} insured banks with assets >= USD {FDIC_MIN_ASSETS_K / 1e6:.0f} bn")
    return n


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "all"
    if cmd in ("eba", "all"):
        run_eba(refresh="--refresh" in argv)
    if cmd in ("fdic", "all"):
        run_fdic()
    if cmd not in ("eba", "fdic", "all"):
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
