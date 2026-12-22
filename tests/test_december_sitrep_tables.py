"""Verify the recaptioned and shifted December grids against archived PDFs."""
import json
from pathlib import Path

import pytest

from sitrep_tables import extract_five_tables, table_4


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
