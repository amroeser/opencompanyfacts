"""ocf: the Open Company Facts API from the command line (standard library argparse on top of the generated SDK).

    ocf search siemens --country DE
    ocf company asml-holding-n-v
    ocf financials asml-holding-n-v --statement IS --as-of 2024-03-31 --csv
    ocf ratios asml-holding-n-v --json
    ocf peers asml-holding-n-v
    ocf news asml-holding-n-v --limit 5
    ocf prices asml-holding-n-v --from 2025-01-01 --interval 1wk
    ocf filings asml-holding-n-v --type AR
    ocf export asml-holding-n-v --out ./asml          # company.json, financials.csv, ratios.csv, filings.csv
    ocf export --snapshots                             # the instance's bulk snapshots (Parquet, DuckDB)

Settings: --api or OCF_API_URL (default http://localhost:8765), --key or OCF_API_KEY (sent as X-API-Key; never put a
key on the command line of a shared machine, use the environment). Output: a text table, --csv or --json (the API's
own JSON, unchanged). Exit codes: 0 ok, 1 API or network error, 2 usage error, 3 not found.
Companies are given by slug, id, LEI, CIK or a name that matches exactly one company.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TextIO

import httpx

from opencompanyfacts import AuthenticatedClient, Client

DEFAULT_API = "http://localhost:8765"
_LEI = re.compile(r"^[A-Z0-9]{18}[0-9]{2}$", re.I)


class CliError(Exception):
    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# ───────────────────────── API access ─────────────────────────

def make_client(api: str, key: str | None, lang: str | None = None) -> Client:
    """An SDK client; the key goes into the X-API-Key header (the API refuses keys in URLs)."""
    headers = {"User-Agent": "ocf-cli", **({"Accept-Language": lang} if lang else {})}
    if key:
        return AuthenticatedClient(base_url=api.rstrip("/"), token=key, prefix="", auth_header_name="X-API-Key",
                                   headers=headers, timeout=httpx.Timeout(60.0))
    return Client(base_url=api.rstrip("/"), headers=headers, timeout=httpx.Timeout(60.0))


def get(client: Client, path: str, params: dict | None = None, *, text: bool = False) -> Any:
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    try:
        r = client.get_httpx_client().get(path, params=clean)
    except httpx.HTTPError as e:
        raise CliError(f"API not reachable ({e.__class__.__name__}): {e}") from None
    if r.status_code >= 400:
        try:
            body = r.json()
            detail = body.get("detail") or body.get("title") if isinstance(body, dict) else None
        except ValueError:
            detail = None
        raise CliError(f"HTTP {r.status_code} for {path}: {detail or r.text[:200]}", 3 if r.status_code == 404 else 1)
    return r.text if text else r.json()


def company(client: Client, key: str) -> dict:
    """The company record for a slug or id, else the one company a LEI, CIK or name matches."""
    try:
        return get(client, f"/v1/companies/{key}")
    except CliError as e:
        if e.code != 3:
            raise
    hits = (get(client, "/v1/companies", {"q": key, "limit": 5}) or {}).get("items") or []
    exact = [h for h in hits if key.upper() in (h.get("lei") or "", h.get("slug", "").upper(), h.get("name", "").upper())]
    pick = exact if len(exact) == 1 else hits
    if len(pick) == 1:
        return get(client, f"/v1/companies/{pick[0]['slug']}")
    if not pick:
        raise CliError(f"No company matches {key!r}. Try: ocf search {key}", 3)
    names = ", ".join(f"{h['name']} ({h['slug']})" for h in pick)
    raise CliError(f"{key!r} matches several companies: {names}. Pass a slug.", 3)


# ───────────────────────── output ─────────────────────────

def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.4g}"
    return str(v)


def write_table(rows: list, columns: list, out: TextIO) -> None:
    cells = [[str(c) for c in columns]] + [[_fmt(r.get(c)) for c in columns] for r in rows]
    widths = [max(len(row[i]) for row in cells) for i in range(len(columns))]
    for n, row in enumerate(cells):
        out.write("  ".join(c.rjust(w) if n and _numeric(c) else c.ljust(w) for c, w in zip(row, widths)).rstrip() + "\n")
        if n == 0:
            out.write("  ".join("-" * w for w in widths) + "\n")


def _numeric(s: str) -> bool:
    return bool(s) and bool(re.fullmatch(r"-?[\d,]+(\.\d+)?(e[+-]?\d+)?%?", s))


def write_csv(rows: list, columns: list, out: TextIO) -> None:
    w = csv.DictWriter(out, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c) for c in columns})


def emit(args, payload: Any, rows: list, columns: list, out: TextIO) -> None:
    if args.format == "json":
        out.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    elif args.format == "csv":
        write_csv(rows, columns, out)
    else:
        write_table(rows, columns, out)


# ───────────────────────── shaping (pure) ─────────────────────────

def financial_rows(data: dict, long: bool = False) -> tuple[list[dict], list[str]]:
    """Wide (one row per line item, one column per period) or long (one row per value, with its source)."""
    rows = data.get("rows") or []
    periods = sorted({p for r in rows for p in (r.get("values") or {})}, reverse=True)
    if long:
        out = [{"code": r["code"], "label": r.get("label"), "statement": r.get("statement"), "period": p, "value": v.get("value"),
                "source_filing_id": v.get("source_filing_id"), "concept": v.get("concept"), "known_from": v.get("known_from"),
                "page": v.get("page")}
               for r in rows for p, v in (r.get("values") or {}).items()]
        return out, ["code", "label", "statement", "period", "value", "source_filing_id", "concept", "known_from", "page"]
    out = [{"code": r["code"], "label": r.get("label"), "statement": r.get("statement"),
            **{p: (r["values"].get(p) or {}).get("value") for p in periods}} for r in rows]
    return out, ["code", "label", "statement", *periods]


def ratio_rows(data: dict) -> tuple[list[dict], list[str]]:
    years = [str(y) for y in data.get("years") or []]
    out = []
    for rt in data.get("ratios") or []:
        vals = rt.get("values") or {}
        out.append({"code": rt.get("code"), "label": rt.get("label"),
                    **{y: (vals.get(y) or {}).get("value") for y in years}})
    return out, ["code", "label", *years]


# ───────────────────────── commands ─────────────────────────

def cmd_search(args, client, out):
    d = get(client, "/v1/companies", {"q": args.query, "country": args.country, "limit": args.limit})
    rows = d.get("items") or []
    emit(args, d, rows, ["slug", "name", "country_code", "lei", "ticker", "filings", "latest_filing_at"], out)


def cmd_company(args, client, out):
    c = company(client, args.company)
    if args.format == "json":
        return emit(args, c, [], [], out)
    ind = (c.get("industry") or {}).get("label")
    fields = [("name", c.get("name")), ("slug", c.get("slug")), ("legal_name", c.get("legal_name")), ("country", c.get("country_name")),
              ("lei", c.get("lei")), ("cik", c.get("cik")), ("industry", ind), ("oics", c.get("oics_code")),
              ("isins", ", ".join(c.get("isins") or [])), ("ticker", c.get("ticker")), ("website", c.get("homepage_url")),
              ("listing_status", c.get("listing_status")), ("filings", c.get("filings_count"))]
    emit(args, c, [{"field": k, "value": v} for k, v in fields if v not in (None, "")], ["field", "value"], out)


def cmd_financials(args, client, out):
    c = company(client, args.company)
    d = get(client, f"/v1/companies/{c['slug']}/financials",
            {"statement": args.statement, "period": args.period, "from_year": args.from_year, "to_year": args.to_year, "as_of": args.as_of})
    rows, cols = financial_rows(d, args.long)
    emit(args, d, rows, cols, out)
    if args.format == "table":
        sys.stderr.write(f"{c['name']} · {d.get('currency') or ''} · full currency units"
                         + (f" · as known on {args.as_of}" if args.as_of else "") + " · sources: ocf financials --long\n")


def cmd_ratios(args, client, out):
    c = company(client, args.company)
    d = get(client, f"/v1/companies/{c['slug']}/ratios", {"from_year": args.from_year, "to_year": args.to_year, "as_of": args.as_of})
    rows, cols = ratio_rows(d)
    emit(args, d, rows, cols, out)


def cmd_peers(args, client, out):
    c = company(client, args.company)
    d = get(client, f"/v1/companies/{c['slug']}/peers/industry", {"limit": args.limit})
    metrics = [m["code"] for m in d.get("columns") or []]
    rows = [{"slug": r.get("slug"), "name": r.get("name"), "country": r.get("country_code"), "year": r.get("fiscal_year"),
             "currency": r.get("currency"), "self": "*" if r.get("is_self") else "", **(r.get("values") or {})} for r in d.get("items") or []]
    emit(args, d, rows, ["slug", "name", "country", "year", "currency", "self", *metrics], out)
    if args.format == "table" and d.get("basis_label"):
        sys.stderr.write(f"peers by {d['basis_label']}\n")


def cmd_news(args, client, out):
    c = company(client, args.company)
    d = get(client, f"/v1/companies/{c['slug']}/news", {"limit": args.limit})
    rows = [{"published": (i.get("published_at") or "")[:16].replace("T", " "), "source": i.get("source_name"), "title": i.get("title"),
             "url": i.get("url")} for i in d.get("items") or []]
    emit(args, d, rows, ["published", "source", "title", "url"], out)
    if args.format == "table" and d.get("attribution"):
        sys.stderr.write(d["attribution"] + "\n")


def cmd_prices(args, client, out):
    c = company(client, args.company)
    d = get(client, f"/v1/companies/{c['slug']}/prices", {"from": args.from_date, "to": args.to_date, "interval": args.interval})
    emit(args, d, d.get("bars") or [], ["date", "open", "high", "low", "close", "adj_close", "volume"], out)
    sys.stderr.write(f"{d.get('symbol') or ''} {d.get('currency') or ''} · {d.get('attribution') or d.get('provider') or ''} "
                     "· display only, the provider's terms do not allow redistribution\n")


def cmd_filings(args, client, out):
    c = company(client, args.company)
    d = get(client, f"/v1/companies/{c['id']}/filings", {"type": args.type, "year": args.year, "limit": args.limit})
    rows = [{**f, "released": (f.get("released_at") or "")[:10]} for f in d]
    emit(args, d, rows, ["released", "type_code", "fiscal_year", "title", "source_name", "id"], out)


def cmd_export(args, client, out):
    if args.snapshots:
        d = get(client, "/v1/exports")
        rows = [{"date": s.get("date"), "files": len(s.get("files") or []), "licence": (s.get("licence") or "").splitlines()[0][:60]}
                for s in d]
        return emit(args, d, rows, ["date", "files", "licence"], out)
    if not args.company or not args.out:
        raise CliError("export needs a company and --out DIR (or --snapshots)", 2)
    c = company(client, args.company)
    target = Path(args.out)
    target.mkdir(parents=True, exist_ok=True)
    fin = get(client, f"/v1/companies/{c['slug']}/financials", {"as_of": args.as_of, "period": "annual"})
    rat = get(client, f"/v1/companies/{c['slug']}/ratios", {"as_of": args.as_of})
    fil = get(client, f"/v1/companies/{c['id']}/filings", {"limit": 200})
    written = []

    def save(name: str, rows: list, cols: list) -> None:
        with open(target / name, "w", newline="", encoding="utf-8") as f:
            write_csv(rows, cols, f)
        written.append(name)

    (target / "company.json").write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
    written.append("company.json")
    save("financials.csv", *financial_rows(fin, long=True))
    save("ratios.csv", *ratio_rows(rat))
    save("filings.csv", [{**f, "released": (f.get("released_at") or "")[:10]} for f in fil],
         ["released", "type_code", "fiscal_year", "fiscal_period", "title", "source_name", "source_licence", "source_url", "id"])
    out.write(f"wrote {', '.join(written)} to {target}" + (f" (figures as known on {args.as_of})" if args.as_of else "") + "\n")


# ───────────────────────── parser ─────────────────────────

def parser() -> argparse.ArgumentParser:
    # the shared options are accepted before and after the command; SUPPRESS keeps a subcommand from resetting a value
    # given before it (argparse copies sub-parser defaults over the main namespace)
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--api", help=f"API base URL (env OCF_API_URL, default {DEFAULT_API})")
    common.add_argument("--key", help="API key (better: env OCF_API_KEY)")
    common.add_argument("--lang", choices=["en", "de"], help="language of labels")
    fmt = common.add_mutually_exclusive_group()
    fmt.add_argument("--format", choices=["table", "csv", "json"])
    fmt.add_argument("--csv", dest="format", action="store_const", const="csv", help="CSV output")
    fmt.add_argument("--json", dest="format", action="store_const", const="json", help="the API's JSON, unchanged")

    p = argparse.ArgumentParser(prog="ocf", description="Open Company Facts from the command line.", parents=[common])
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    def add(name: str, fn: Callable, help_: str, company_arg: bool = True) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_, description=help_, parents=[common])
        if company_arg:
            sp.add_argument("company", help="slug, id, LEI, CIK or a name that matches one company")
        sp.set_defaults(fn=fn)
        return sp

    sp = add("search", cmd_search, "find companies by name, LEI or CIK", company_arg=False)
    sp.add_argument("query")
    sp.add_argument("--country", help="ISO country code(s), e.g. DE or DE,NL")
    sp.add_argument("--limit", type=int, default=20)
    add("company", cmd_company, "master data of one company")
    sp = add("financials", cmd_financials, "standardised statements (every value with its source filing)")
    sp.add_argument("--statement", choices=["IS", "BS", "CF", "CI", "EQ", "SUP", "all"], default="all")
    sp.add_argument("--period", choices=["annual", "interim", "all"], default="annual")
    sp.add_argument("--from-year", type=int)
    sp.add_argument("--to-year", type=int)
    sp.add_argument("--as-of", help="ISO date: the figures as they were known then (point in time)")
    sp.add_argument("--long", action="store_true", help="one row per value with source filing, concept and known_from")
    sp = add("ratios", cmd_ratios, "ratios with formula inputs from standardised annual values")
    sp.add_argument("--from-year", type=int)
    sp.add_argument("--to-year", type=int)
    sp.add_argument("--as-of")
    sp = add("peers", cmd_peers, "industry peers with key metrics")
    sp.add_argument("--limit", type=int, default=10)
    sp = add("news", cmd_news, "latest headlines (link-out; third-party content)")
    sp.add_argument("--limit", type=int, default=20)
    sp = add("prices", cmd_prices, "share price bars (display only; never redistribute)")
    sp.add_argument("--from", dest="from_date", help="YYYY-MM-DD")
    sp.add_argument("--to", dest="to_date", help="YYYY-MM-DD")
    sp.add_argument("--interval", choices=["1d", "1wk"], default="1d")
    sp = add("filings", cmd_filings, "the company's filings, newest first")
    sp.add_argument("--type", action="append", help="type code, e.g. AR (repeatable)")
    sp.add_argument("--year", type=int)
    sp.add_argument("--limit", type=int, default=50)
    sp = add("export", cmd_export, "write company.json and CSV files of one company, or list bulk snapshots", company_arg=False)
    sp.add_argument("company", nargs="?")
    sp.add_argument("--out", help="target directory")
    sp.add_argument("--as-of", help="figures as known on this ISO date")
    sp.add_argument("--snapshots", action="store_true", help="list the bulk snapshots of the instance instead")
    return p


def main(argv: Iterable[str] | None = None, client: Client | None = None, out: TextIO | None = None) -> int:
    args = parser().parse_args(list(argv) if argv is not None else None)
    args.format = getattr(args, "format", None) or "table"
    out = out or sys.stdout
    if client is None:
        client = make_client(getattr(args, "api", None) or os.environ.get("OCF_API_URL") or DEFAULT_API,
                             getattr(args, "key", None) or os.environ.get("OCF_API_KEY"), getattr(args, "lang", None))
    try:
        args.fn(args, client, out)
    except CliError as e:
        sys.stderr.write(f"ocf: {e}\n")
        return e.code
    except BrokenPipeError:   # ocf ... | head
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
