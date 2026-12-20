"""Bank names from the EBA file as users read them: no masked placeholder ('XXXXXXXXXXXXXXXXXXXX', EUR 695 bn),
no mojibake ('CoÃ¶peratieve'), no footnote marks or dangling dashes; stored rows repaired by app.guards."""
from __future__ import annotations

from datetime import date

from app.banks import bad_names, clean_bank_name, fix_mojibake, masked_id, repair_names, valid_lei


def test_names_are_cleaned_by_rule():
    assert clean_bank_name("CoÃ¶peratieve Rabobank U.A.(1)") == "Coöperatieve Rabobank U.A."
    assert clean_bank_name("Norddeutsche Landesbank - Girozentrale -") == "Norddeutsche Landesbank - Girozentrale"
    assert clean_bank_name("ING Groep N.V. *") == "ING Groep N.V."
    assert clean_bank_name("XXXXXXXXXXXXXXXXXXXX") is None
    assert clean_bank_name("---") is None
    for ok in ("Société générale S.A.", "Länsförsäkringar Bank AB - gruppen", "Raiffeisen-Holding Niederösterreich-Wien"):
        assert clean_bank_name(ok) == ok


def test_mojibake_repair_leaves_correct_text_alone():
    assert fix_mojibake("Caixa Geral de DepÃ³sitos") == "Caixa Geral de Depósitos"
    assert fix_mojibake("SÃO PAULO") == "SÃO PAULO"
    assert fix_mojibake("Crédit") == "Crédit"


def test_masked_ids_and_lei_check_digits():
    assert masked_id("XXXXXXXXXXXXXXXXXXXX") and masked_id("") and not masked_id("FR969500TJ5KRTCJQWXH")
    assert valid_lei("DG3RU1DBUFHT4ZF9WN62") and not valid_lei("XXXXXXXXXXXXXXXXXXXX")


def test_stored_names_are_repaired():
    from app.db import connect
    with connect() as conn:
        try:
            for eid, name in (("YYYYYYYYYYYYYYYYYYYY", "YYYYYYYYYYYYYYYYYYYY"), ("TESTBANK000000000001", "TeÃ¶st Bank(2)")):
                conn.execute("""insert into bank_metrics (source, entity_id, entity_name, ref_date, metric, value, unit, source_url)
                                values ('eba', %s, %s, %s, 'total_assets', 1, 'eur_m', 'test')""", (eid, name, date(1999, 12, 31)))
            assert {r["entity_id"] for r in bad_names(conn)} >= {"YYYYYYYYYYYYYYYYYYYY", "TESTBANK000000000001"}
            repair_names(conn, online=False)
            assert not conn.execute("select 1 from bank_metrics where entity_id = 'YYYYYYYYYYYYYYYYYYYY'").fetchone()
            assert conn.execute("select entity_name from bank_metrics where entity_id = 'TESTBANK000000000001'").fetchone()["entity_name"] == "Teöst Bank"
            assert not bad_names(conn)
        finally:
            conn.rollback()


def test_any_bank_can_be_compared_by_its_supervisor_id():
    from fastapi.testclient import TestClient

    from app.db import connect
    from app.main import app
    with connect() as conn:
        r = conn.execute("select entity_id from bank_metrics where source = 'eba' and company_id is null limit 1").fetchone()
    if not r:
        return
    res = TestClient(app).get(f"/v1/banks/compare?company=eba:{r['entity_id']}")
    assert res.status_code == 200 and [i["entity_id"] for i in res.json()["items"]] == [r["entity_id"]]
