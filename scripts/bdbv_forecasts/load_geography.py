"""Build location histories from reconciled SitRep totals and INRB zone series."""
import csv
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
import sys
import unicodedata

if __package__:
    from .reconciled_sitreps import load_reconciled_originals
else:
    from reconciled_sitreps import load_reconciled_originals

METRICS = ("cases", "deaths")
ZONE_ALIASES = {
    "drodo": "drodro",
    "gety": "gethy",
    "rumba": "rimba",
    "lubungatshopo": "lubunga",
}
PROVINCE_LABELS = {"basuele": "Bas-Uélé", "hautuele": "Haut-Uélé"}


def key(value):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower())


def counts(row):
    cases, deaths = (row.get(f"cumulative_{metric}") for metric in METRICS)
    if type(cases) is int and type(deaths) is int and 0 <= deaths <= cases:
        return {"cases": cases, "deaths": deaths}
    return None


def load_sitreps(published, national):
    accepted = defaultdict(list)
    dakwa = set()
    index = json.loads((published / "table_index.json").read_text())
    for entry in index["reports"]:
        snapshot = entry.get("snapshot_path")
        if not snapshot or entry["date"] not in national:
            continue
        path = published / snapshot
        if not path.is_file():
            continue
        doc = json.loads(path.read_text())
        day = doc["date"]
        if day != entry["date"] or doc.get("source_sha256") != entry["sha256"]:
            continue
        tables = doc["tables"]
        rows = tables.get("table_2", {}).get("rows", [])
        names = {key(row.get("health_zone", "")) for row in rows}
        if "ango" not in names and any(
            key(row.get("health_zone", "")) == "dakwa"
            and key(row.get("province", "")) == "basuele"
            and counts(row) == {"cases": 1, "deaths": 0}
            for row in rows
        ):
            dakwa.add(day)

        table = tables.get("table_1", {})
        rows = table.get("rows", [])
        flags = {flag.get("reason") for flag in table.get("flags", [])}
        if table.get("status") != "MACHINE_VALIDATED" and flags != {"table1_missing_provincial_or_national_totals"}:
            continue
        values = [(row.get("scope"), counts(row)) for row in rows]
        if len(values) < 2 or any(not name or not total for name, total in values):
            continue
        by_province = {key(name): {"name": PROVINCE_LABELS.get(key(name), name), **total} for name, total in values}
        if len(by_province) != len(values):
            continue
        if all(sum(row[metric] for row in by_province.values()) == national[day][metric] for metric in METRICS):
            accepted[day].append(by_province)

    provinces = defaultdict(list)
    for day, versions in sorted(accepted.items()):
        if any(version != versions[0] for version in versions[1:]):
            continue
        for ident, record in versions[0].items():
            provinces[ident].append({"date": day, **record})
    return provinces, dakwa


def load_zones(folder, dakwa, published=None):
    geometry = json.loads((folder / "drc_health_zones.geojson").read_text())
    provinces = defaultdict(set)
    province_names = dict(PROVINCE_LABELS)
    for feature in geometry["features"]:
        props = feature["properties"]
        canonical = key(props["nom"])
        province = key(props["province"])
        province_names.setdefault(province, props["province"])
        provinces[ZONE_ALIASES.get(canonical, canonical)].add(province)
    provinces["lubunga"].add("tshopo")
    provinces["dakwa"].add("basuele")

    by_zone = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    names = defaultdict(set)
    for metric in METRICS:
        col = f"cumulative_confirmed_{metric}"
        with (folder / f"insp_sitrep__{col}__daily.csv").open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not {"nom", "date", col}.issubset(reader.fieldnames or ()):
                raise ValueError(f"Unexpected zone CSV columns for {metric}")
            for row in reader:
                name = row["nom"].strip()
                canonical = key(name)
                ident = ZONE_ALIASES.get(canonical, canonical)
                try:
                    day = date.fromisoformat(row["date"]).isoformat()
                except ValueError:
                    continue
                value = row[col].strip()
                if len(provinces[ident]) != 1 or not re.fullmatch(r"[0-9]+", value):
                    continue
                names[ident].add(name)
                by_zone[ident][day][metric].add(int(value))

    for day, values in by_zone.get("ango", {}).items():
        if values["cases"] == {1} and values["deaths"] == {0} and day not in by_zone.get("dakwa", {}):
            if day in dakwa:
                by_zone["dakwa"][day] = values.copy()
                names["dakwa"].add("Dakwa")
            values.clear()

    latest = max((day for days in by_zone.values() for day, values in days.items()
                  if values.get("cases") or values.get("deaths")), default="")
    if published is not None:
        for day, report in load_reconciled_originals(published, latest).items():
            for row in report["zones"]:
                ident = key(row["name"])
                ident = ZONE_ALIASES.get(ident, ident)
                if provinces[ident] != {key(row["province"])}:
                    continue
                names[ident].add(row["name"])
                for metric in METRICS:
                    by_zone[ident][day][metric].add(row[metric])

    zones = []
    for ident, days in sorted(by_zone.items()):
        name = next((label for label in sorted(names[ident]) if key(label) == ident), sorted(names[ident])[0])
        series = []
        for day, values in sorted(days.items()):
            totals = {metric: next(iter(options)) for metric, options in values.items() if len(options) == 1}
            if not totals or totals.get("deaths", 0) > totals.get("cases", float("inf")):
                continue
            series.append({"date": day, **totals})
        if series:
            province = next(iter(provinces[ident]))
            zones.append({"id": f"zone-{province}-{ident}", "scope": "zone", "province": province,
                          "province_name": province_names[province], "name": name, "series": series})
    return zones


def main(folder, published, national_path, out):
    national = {row["date"]: row for row in json.loads(national_path.read_text())}
    provinces, dakwa = load_sitreps(published, national)
    locations = [
        {"id": f"province-{ident}", "scope": "province", "province": ident, "name": series[-1]["name"],
         "series": [{k: v for k, v in row.items() if k != "name"} for row in series]}
        for ident, series in sorted(provinces.items())
    ]
    locations.extend(load_zones(folder, dakwa, published))
    out.write_text(json.dumps(locations, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*(Path(arg) for arg in sys.argv[1:]))
