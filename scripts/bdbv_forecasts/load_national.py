#!/usr/bin/env python3
"""Join the national reporting series from two pinned public INRB CSV tables."""

import csv
from datetime import date
import json
from pathlib import Path
import re
import sys

if __package__:
    from .reconciled_sitreps import load_reconciled_originals
else:
    from reconciled_sitreps import load_reconciled_originals

def load_counts(path, metric):
    column = f"national_cumulative_confirmed_{metric}"
    counts = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.DictReader(handle)
        if not {"nom", "date", column}.issubset(rows.fieldnames or []):
            raise ValueError(f"Unexpected columns in {path.name}")
        for row in rows:
            if row["nom"].strip() != "DRC":
                continue
            day = date.fromisoformat(row["date"]).isoformat()
            value = row[column].strip()
            if value.upper() in {"", "NA", "N/A", "ND", "NR", "NULL"}:
                continue
            number = re.sub(r"[ \u00a0\u202f]", "", value)
            if not re.fullmatch(r"[0-9]+", number):
                raise ValueError(f"Invalid cumulative {metric} on {day}")
            value = int(number)
            if day in counts and counts[day] != value:
                raise ValueError(f"Conflicting cumulative {metric} on {day}")
            counts[day] = value
    return counts


def main(folder, output, published=Path("published")):
    counts = {
        metric: load_counts(folder / f"insp_sitrep__national_cumulative_confirmed_{metric}__daily.csv", metric)
        for metric in ("cases", "deaths")
    }
    days = sorted(counts["cases"].keys() & counts["deaths"].keys())
    records = [
        {"date": day, **{metric: series[day] for metric, series in counts.items()}}
        for day in days
        if counts["deaths"][day] <= counts["cases"][day]
    ]
    if not records:
        raise ValueError("The national series has no paired observations")
    for day, report in load_reconciled_originals(published, records[-1]["date"]).items():
        records.append({
            "date": day, **report["national"], "original_sitrep_number": report["report_number"],
            "original_source_url": report["source_url"], "original_pdf_sha256": report["source_pdf_sha256"],
        })
    output.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*(Path(path) for path in sys.argv[1:]))
