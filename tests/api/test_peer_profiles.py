"""Business profiles (app.valuation.profiles) and peers by text similarity (app.valuation.peers)."""
from __future__ import annotations

import numpy as np

from app.valuation import peers, profiles


def test_centring_removes_the_language_and_keeps_the_business():
    rng = np.random.default_rng(1)
    business = rng.normal(size=(4, 8))
    german = np.ones(8) * 3.0            # what all German reports share, whatever the business
    v = np.vstack([business + german, business])
    c = profiles.centre(v, np.array(["de"] * 4 + ["other"] * 4))
    cos = c @ c.T
    assert np.allclose(np.linalg.norm(c, axis=1), 1.0)
    assert all(cos[i, i + 4] > 0.999 for i in range(4))       # the same business in two languages
    raw = v / np.linalg.norm(v, axis=1, keepdims=True)
    assert (raw @ raw.T)[0, 1] > (raw @ raw.T)[0, 4]          # before: a German neighbour beats the same business in English


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class Conn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=None):
        return Rows([r for r in self.rows if r["id"] in params[1]])


def test_a_peer_by_text_must_share_the_sector(monkeypatch):
    rows = [{"id": "a", "oics_code": "HC.PH.PHA.RXB", "revenue": 1.0, "currency": "USD"}, {"id": "b", "oics_code": "IN.TP.LOG.LND", "revenue": 1.0, "currency": "USD"},
            {"id": "c", "oics_code": None, "revenue": 1.0, "currency": "USD"}]
    monkeypatch.setattr(profiles, "neighbours", lambda conn, cid, n, s: {"a": 0.72, "b": 0.66, "c": 0.6})
    got, sim = peers.text_candidates(Conn(rows), "me", "HC.PH.BIO.CMB")
    assert [r["id"] for r in got] == ["a"] and sim == {"a": 0.72}         # AbbVie-CSX is close in words, not in business
    got, _ = peers.text_candidates(Conn(rows), "me", "")                    # no class of its own: close profiles from anywhere
    assert {r["id"] for r in got} == {"a", "b", "c"}
    monkeypatch.setattr(profiles, "neighbours", lambda conn, cid, n, s: {})
    assert peers.text_candidates(Conn(rows), "me", "HC.PH.BIO.CMB") == ([], {})


def test_stored_profiles_are_normalised_and_a_company_is_not_its_own_neighbour():
    from app.db import connect
    with connect() as conn:
        if not conn.execute("select to_regclass('company_profiles') as t").fetchone()["t"]:
            return
        r = conn.execute("select company_id::text as id from company_profiles limit 1").fetchone()
        if not r:
            return
        near = profiles.neighbours(conn, r["id"], 5)
        assert r["id"] not in near and all(-1.0 <= s <= 1.0 + 1e-6 for s in near.values())
        assert list(near.values()) == sorted(near.values(), reverse=True)
