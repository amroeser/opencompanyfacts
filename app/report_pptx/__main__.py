"""python -m app.report_pptx make <company> --out FILE [--pictures DIR] [--model-out FILE]     from the database (read only)
python -m app.report_pptx from-model MODEL.json --out FILE [--pictures DIR]                  from a stored model

--pictures DIR: the prepared picture set (motif-<name>.json, as report_pdf.pictures.prefetch writes it); default is the set of the PDF
report. The set is chosen from by sector and company; where there is none, PowerPoint shapes take the place. Nothing is downloaded."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.report_pptx")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("make", "from-model"):
        q = sub.add_parser(name)
        q.add_argument("key")
        q.add_argument("--out", required=True, type=Path)
        q.add_argument("--pictures", type=Path)
        q.add_argument("--ledger", type=Path, help="write every printed number with its source as JSON")
        q.add_argument("--model-out", type=Path)
        q.add_argument("--language", choices=["de", "en"], default="de", help="standard and calm deck")
        q.add_argument("--theme", choices=["standard", "calm", "five", "long", "a", "b"], default="standard", help="standard = base of 3 December 2026 in five parts; calm = one statement and one visual per slide; five = denser; long = with appendix; a = frozen compact deck; b = the same content, publication theme")
    a = p.parse_args(argv)
    from app.report_pptx import calm, check, slides
    if a.cmd == "make":
        from app.db import connect
        from app.report_pdf import data
        with connect() as conn:
            conn.execute("set transaction read only")
            from app.qualitative.attach import attach
            model = slides.normal(attach(conn, data.build(conn, a.key), {}))
            conn.rollback()
    else:
        model = json.loads(Path(a.key).read_text("utf-8"))
    from app.report_pdf import jobs
    from app.report_pdf import pictures as pool
    pics = pool.choose(model["company"], 4, a.pictures or jobs.pictures_dir(), art=False)
    if a.theme != "standard" and model.get("labels"):
        raise SystemExit("These figures are the last four quarters. Only --theme standard can name such periods.")
    t = time.monotonic()
    if a.theme == "standard":
        from app.report_pptx import standard
        r = standard.make(model, pics, a.out, a.language)
    elif a.theme == "calm":
        r = calm.make(model, pics, a.out, a.language)
    elif a.theme == "a":
        from app.report_pptx.classic import slides as maker
        r = maker.make(model, pics, a.out)
    elif a.theme == "b":
        from app.report_pptx.open_design import deck as maker
        r = maker.make(model, pics, a.out)
    else:
        r = slides.make(model, pics, a.out)
    sec = round(time.monotonic() - t, 2)
    if a.ledger:
        a.ledger.write_text(json.dumps({"numbers": r["ledger"], "sources": r["sources"]}, ensure_ascii=False, indent=1), "utf-8")
    if a.model_out:
        a.model_out.write_text(json.dumps(model, ensure_ascii=False), "utf-8")
    if a.theme == "b":
        from app.report_pptx.open_design import check
    bad = check.run(a.out, r, model) if a.theme != "a" else check.package(a.out)
    print(json.dumps({"file": str(a.out), "type": r["type"], "slides": r["slides"], "bytes": r["bytes"], "seconds": sec, "findings": bad}, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
