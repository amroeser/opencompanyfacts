"""Release gate (app/release_gate.py): distributions, cohort rankings, the audit's findings, the Markdown report and a
freeze against the test database."""
from __future__ import annotations

import json

import pytest

from app import release_gate as rg


def comp(slug, cohort, quality, piotroski=6.0, q_in=4, p_in=9, years=3, **kw):
    return {"slug": slug, "name": slug.upper(), "cohort": cohort, "years": years, "quality": quality, "quality_inputs": q_in,
            "piotroski": piotroski, "piotroski_inputs": p_in, **kw}


def base_companies():
    return [comp(f"hc{i}", "HC", 90 - i) for i in range(30)] + [comp(f"tc{i}", "TC", 80 - 2 * i, altman=3.0) for i in range(12)]


def test_distribution():
    d = rg.distribution([1.0, 2.0, 3.0, 4.0, 100.0], 10, [4, 4, 2])
    assert d["n"] == 5 and d["coverage"] == 0.5 and d["p50"] == 3.0 and d["min"] == 1.0 and d["max"] == 100.0
    assert d["distinct"] == 5 and d["share_at_max"] == 0.2 and d["mean_inputs"] == 3.333
    assert rg.distribution([], 3) == {"n": 0, "coverage": 0.0}
    assert rg.distribution([float("nan"), 2.0], 2)["n"] == 1


def test_snapshot_ranks_cohorts_and_all():
    s = rg.build_snapshot(base_companies(), top_n=5, created_at="2026-12-13T00:00:00+00:00")
    assert set(s["cohorts"]) == {"ALL", "HC", "TC"} and s["cohorts"]["HC"]["size"] == 30
    assert [t["slug"] for t in s["cohorts"]["HC"]["top"]] == ["hc0", "hc1", "hc2", "hc3", "hc4"]
    assert s["cohorts"]["ALL"]["ranks"]["hc0"] == 1 and s["cohorts"]["TC"]["ranks"]["tc0"] == 1
    assert "altman" in s["signals"] and s["cohorts"]["TC"]["signals"]["altman"]["distinct"] == 1
    json.dumps(s)                                        # serialisable as it is written


def test_audit_finds_movers_saturation_constants_low_inputs_and_drift():
    base = rg.build_snapshot(base_companies(), top_n=5, created_at="2026-12-06T00:00:00+00:00")
    cur_c = base_companies()
    cur_c[25]["quality"] = 99.0                          # hc25 jumps from 26th to 1st
    cur_c[1]["quality_inputs"] = 2                       # a leader on 2 of 4 quality pillars
    cur_c[2]["years"] = 1
    for c in cur_c:
        if c["cohort"] == "HC":
            c["piotroski"] = 9.0                         # every company at the top of the scale
    cur_c += [comp(f"en{i}", "EN", 50.0) for i in range(6)]   # a new cohort
    cur = rg.build_snapshot(cur_c, top_n=5, created_at="2026-12-13T00:00:00+00:00")
    f = rg.audit(base, cur, top_n=5)
    mv = {(m["cohort"], m["slug"]): m for m in f["movers"]}
    assert mv[("HC", "hc25")]["before"] == 26 and mv[("HC", "hc25")]["now"] == 1 and mv[("HC", "hc25")]["event"] == "entered top"
    assert mv[("HC", "hc4")]["event"] == "left top"
    assert f["movers"][0]["slug"] == "hc25"              # the largest jump first
    assert any(s["cohort"] == "HC" and s["signal"] == "piotroski" and s["side"] == "max" for s in f["saturated"]) is False   # constant, not saturated
    assert any(c["cohort"] == "HC" and c["signal"] == "piotroski" for c in f["constant"])
    assert any(c["cohort"] == "TC" and c["signal"] == "altman" for c in f["constant"])
    low = {x["slug"]: x for x in f["low_inputs"] if x["cohort"] == "HC"}
    assert "quality on 2 of 4 inputs" in low["hc1"]["why"] and "one fiscal year of figures" in low["hc2"]["why"]
    assert any(d["cohort"] == "HC" and d["signal"] == "piotroski" and d["what"] == "median" for d in f["drift"])
    assert {"cohort": "EN", "event": "new", "before": None, "now": 6} in f["cohorts"]
    assert rg.blocking(f) >= 3
    md = rg.render(f, base, cur, top_n=5)
    for h in ("## Movers", "## Saturated signals", "## Constant signals", "## Leaders on low inputs", "## Distribution drift", "## Cohorts"):
        assert h in md
    assert "Blocking findings" in md and "HC25" in md


def test_saturation_and_gone_cohort():
    base = rg.build_snapshot(base_companies() + [comp("x1", "XX", 10.0)], created_at="2026-12-06T00:00:00+00:00")
    cs = base_companies()
    for c in cs[:15]:
        c["quality"] = 100.0                              # half the HC cohort at the maximum
    cur = rg.build_snapshot(cs, created_at="2026-12-13T00:00:00+00:00")
    f = rg.audit(base, cur)
    assert any(s["cohort"] == "HC" and s["signal"] == "quality" and s["side"] == "max" and s["share"] == 0.5 for s in f["saturated"])
    assert {"cohort": "XX", "event": "gone", "before": 1, "now": None} in f["cohorts"]


def test_unchanged_state_has_no_findings_and_empty_sections_are_listed():
    s = rg.build_snapshot(base_companies(), created_at="2026-12-13T00:00:00+00:00")
    f = rg.audit(s, s)
    assert not f["movers"] and not f["drift"] and not f["cohorts"] and rg.blocking(f) == len(f["constant"])
    md = rg.render(f, s, s)
    assert md.count("_none_") >= 3


def test_cli_audit_from_files(tmp_path, capsys):
    base = rg.build_snapshot(base_companies(), created_at="2026-12-06T00:00:00+00:00")
    cs = base_companies()
    cs[20]["quality"] = 95.0
    cur = rg.build_snapshot(cs, created_at="2026-12-13T00:00:00+00:00")
    b, c = rg.write_json(base, tmp_path / "snapshot-2026-12-06.json"), rg.write_json(cur, tmp_path / "cur.json")
    out = tmp_path / "audit.md"
    assert rg.main(["audit", "--baseline", str(b), "--current", str(c), "--out", str(out)]) == 0
    assert "hc20".upper() in out.read_text()
    assert rg.main(["audit", "--baseline", str(b), "--current", str(c), "--out", str(out), "--strict"]) == 3   # constant altman in TC
    with pytest.raises(ValueError):
        rg.read(_bad(tmp_path))


def _bad(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"kind": "other"}))
    return p


def test_freeze_and_weekly_against_the_database(tmp_path):
    from app.db import connect
    try:
        with connect() as conn:
            if not conn.execute("select count(*) as n from company_scores where value is not null").fetchone()["n"]:
                pytest.skip("no scores in the test database")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no database: {e}")
    first = rg.weekly(tmp_path)
    assert first["report"] is None and first["snapshot"]
    snap = rg.read(first["snapshot"])
    assert snap["cohorts"]["ALL"]["size"] == len(snap["companies"]) > 0 and "quality" in snap["signals"]
    second = rg.weekly(tmp_path)                          # same state: a report, no movers
    assert second["report"] and second["findings"]["movers"] == 0 and (tmp_path / "audit-latest.md").exists()
