"""Use complete original INSP snapshots while the INRB export catches up."""
from datetime import date
import json
import re
from urllib.parse import urlparse


ORIGINAL_SOURCE = "Reconciled original INSP SitRep"


def _counts(row):
    pair = {metric: row.get(f"cumulative_{metric}") for metric in ("cases", "deaths")}
    if all(type(value) is int for value in pair.values()) and 0 <= pair["deaths"] <= pair["cases"]:
        return pair
    return None


def _checked_snapshot(snapshot):
    url = snapshot.get("source_url", "")
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc not in {"insp.cd", "www.insp.cd"}:
        return None
    if snapshot.get("status") == "REVISION_REQUIRES_REVIEW":
        return None
    tables = snapshot.get("tables") or {}
    table = tables.get("table_1") or {}
    national = table.get("national") or {}
    counts = _counts(national)
    province_rows = table.get("rows") or []
    provinces = {row.get("scope"): _counts(row) for row in province_rows}
    if (table.get("status") != "MACHINE_VALIDATED" or not counts
            or national.get("scope") != "DRC" or len(provinces) < 2
            or len(provinces) != len(province_rows)
            or any(not name or not pair for name, pair in provinces.items())
            or any(sum(row[metric] for row in provinces.values()) != value
                   for metric, value in counts.items())):
        return None
    zones_table = tables.get("table_2") or {}
    zones = []
    if zones_table.get("status") == "MACHINE_VALIDATED":
        for row in zones_table.get("rows") or []:
            pair = _counts(row)
            if not row.get("health_zone") or row.get("province") not in provinces or not pair:
                return None
            zones.append({"name": row["health_zone"], "province": row["province"], **pair})
        identities = {(row["province"], row["name"]) for row in zones}
        if len(identities) != len(zones) or len(zones) != national.get("health_zones_affected"):
            return None
    return {
        "date": snapshot["date"], "report_number": snapshot["report_number"],
        "source_url": url, "source_pdf_sha256": snapshot["source_sha256"],
        "national": counts, "zones": zones,
    }


def load_reconciled_originals(published, after):
    """Return unique, pinned originals newer than the caller's upstream series."""
    index = published / "table_index.json"
    if not index.is_file():
        return {}
    candidates = {}
    conflicts = set()
    for ref in json.loads(index.read_text(encoding="utf-8")).get("reports", []):
        day = ref.get("date")
        sha = ref.get("sha256") or ""
        report = ref.get("report_number")
        if not isinstance(day, str) or day <= after or not re.fullmatch(r"[a-f0-9]{64}", sha):
            continue
        if type(report) is not int or report <= 0:
            continue
        relative = f"tables/{report:03}_{sha[:12]}.json"
        if ref.get("snapshot_path") != relative:
            continue
        try:
            if date.fromisoformat(day).isoformat() != day:
                continue
            snapshot = json.loads((published / relative).read_text(encoding="utf-8"))
            if (snapshot.get("source_sha256"), snapshot.get("date"), snapshot.get("report_number")) != (sha, day, report):
                continue
            checked = _checked_snapshot(snapshot)
        except (OSError, ValueError, TypeError, KeyError):
            continue
        if checked is None:
            continue
        if day in candidates and candidates[day] != checked:
            conflicts.add(day)
        candidates[day] = checked
    return {day: value for day, value in sorted(candidates.items()) if day not in conflicts}
