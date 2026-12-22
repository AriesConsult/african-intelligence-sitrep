"""Verify the recaptioned and shifted December grids against archived PDFs."""
import json
from pathlib import Path

import pytest

from sitrep_tables import extract_five_tables, table_4
from scripts.bdbv_forecasts.reconciled_sitreps import load_reconciled_originals


QUEUE = Path(__file__).resolve().parents[1] / "review_queue"


def original(report):
    return json.loads(next(QUEUE.glob(f"report_{report}_*.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize(("report", "cases", "deaths", "due", "seen"), [
    (212, 13210, 6598, 31353, 25712),
    (213, 13278, 6635, 32169, 25399),
    (214, 13346, 6678, 28842, 21460),
    (215, 13392, 6710, 31873, 23713),
    (216, 13445, 6741, 30910, 23009),
    (217, 13493, 6767, 25055, 18410),
    (218, 13566, 6800, 26575, 20669),
    (219, 13637, 6843, 25986, 20494),
])
def test_december_national_and_contact_tables(report, cases, deaths, due, seen):
    tables = extract_five_tables(original(report))["tables"]
    national, zones, contacts = (tables[key] for key in ("table_1", "table_2", "table_4"))
    assert national["status"] == "MACHINE_VALIDATED", national["flags"]
    assert zones["status"] == "MACHINE_VALIDATED", zones["flags"]
    assert len(zones["rows"]) == 69
    assert contacts["status"] == "MACHINE_VALIDATED", contacts["flags"]
    assert (national["national"]["cumulative_cases"], national["national"]["cumulative_deaths"]) == (cases, deaths)
    assert (contacts["national"]["contacts_to_follow"], contacts["national"]["contacts_seen"]) == (due, seen)
    assert contacts["national"]["source"]["table_id"] in {"p5-t10", "p5-t12", "p6-t11"}


def test_unnumbered_contact_grid_with_disagreeing_totals_does_not_publish():
    doc = original(219)
    grid = next(t for t in doc["tables"] if t["table_id"] == "p6-t11")
    row = next(r for r in grid["rows"] if "25 986" in r)
    row[row.index("25 986")] = "25 987"
    contact = table_4(doc, {})
    assert contact is None or contact["status"] != "MACHINE_VALIDATED"


def test_original_sitrep_can_extend_bulletins_and_forecasts(tmp_path):
    from generate_bdbv_bulletins import build, FROZEN
    from scripts.bdbv_forecasts.load_national import main as load_national

    snapshot = extract_five_tables(original(219))
    sha = snapshot["source_sha256"]
    relative = f"tables/219_{sha[:12]}.json"
    published = tmp_path / "published"
    (published / "tables").mkdir(parents=True)
    (published / relative).write_text(json.dumps(snapshot))
    (published / "table_index.json").write_text(json.dumps({"reports": [{
        "date": "2026-12-19", "report_number": 219, "sha256": sha, "snapshot_path": relative,
    }]}))
    received = load_reconciled_originals(published, "2026-12-18")["2026-12-19"]
    assert received["national"] == {"cases": 13637, "deaths": 6843}
    assert len(received["zones"]) == 69
    assert any(z["name"] == "Dakwa" and z["cases"] == 1 for z in received["zones"])
    assert load_reconciled_originals(published, "2026-12-19") == {}

    accepted = tmp_path / "accepted.csv"
    accepted.write_text(
        "date,metric_id,geography_raw,curated_value,curated_revision_commit,"
        "acceptance_tier,curated_value_eligible_for_qualified_descriptive_use\n"
        + "".join(
            f"{day},national_cumulative_confirmed_{metric},DRC,{value},{FROZEN},C_PINNED_CURATED_INRB_ONLY,TRUE\n"
            for day, cases, deaths in [("2026-12-13", 13278, 6635), ("2026-12-18", 13566, 6800)]
            for metric, value in [("cases", cases), ("deaths", deaths)]
        )
    )
    output = tmp_path / "bulletins"
    assert build(accepted, output, published=published)["latest"] == "2026-12-19"
    evidence = json.loads((output / "BULLETIN_ANALYTICAL_EVIDENCE.json").read_text())
    assert evidence["days"][-1]["original_sitrep_number"] == 219
    assert evidence["days"][-1]["follow_up_pct"] == 78.9
    assert evidence["days"][-1]["source_commit"] is None
    assert evidence["reconciled_original_sitreps"] == [received]
    for language in ("en", "fr"):
        page = output / f"bdvd2026/bulletins/daily/2026-12-19-{language}.html"
        assert received["source_url"] in page.read_text()

    for metric, value in [("cases", 13566), ("deaths", 6800)]:
        key = f"national_cumulative_confirmed_{metric}"
        (tmp_path / f"insp_sitrep__{key}__daily.csv").write_text(f"nom,date,{key}\nDRC,2026-12-18,{value}\n")
    forecast_input = tmp_path / "national.json"
    load_national(tmp_path, forecast_input, published)
    assert json.loads(forecast_input.read_text())[-1]["original_pdf_sha256"] == sha
