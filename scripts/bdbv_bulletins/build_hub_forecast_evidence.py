#!/usr/bin/env python3
"""Extract like-for-like case forecasts from a pinned public BDBV Hub release."""
import argparse
import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
import hashlib
import io
import json
import math
from pathlib import Path
import re
from urllib.request import Request, urlopen

HUB = 'https://github.com/InsightNet-US/BDBV-Modeling-Hub'
API = 'https://api.github.com/repos/InsightNet-US/BDBV-Modeling-Hub'
RAW = 'https://raw.githubusercontent.com/InsightNet-US/BDBV-Modeling-Hub'
TARGET = 'wk inc confirmed cases'
MODELS = {
    'MOBS-GLEAM_BDBV': 'Mechanistic metapopulation model',
    'ACCIDDA-Chromantis': 'Reporting-delay nowcast and statistical forecast ensemble',
    'seabbs-rwnowcast': 'Reporting-delay nowcast and random-walk forecast baseline',
}
LOCATIONS = {'CD': 'DRC', 'CD-IT': 'Ituri', 'CD-NK': 'Nord-Kivu', 'CD-HU': 'Haut-Uélé'}


def retrieve(url):
    request = Request(url, headers={'User-Agent': 'African-Intelligence-BDBV-Bulletin'})
    with urlopen(request, timeout=45) as response:
        return response.read()


def iso_time(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Timestamps must include their time zone.')
    return parsed


def quantile(values, probability):
    ordered = sorted(values)
    rank = (len(ordered) - 1) * probability
    lower = math.floor(rank)
    upper = math.ceil(rank)
    return round(ordered[lower] + (rank - lower) * (ordered[upper] - ordered[lower]), 2)


def summarize(data, round_end, cutoff):
    groups = defaultdict(dict)
    earliest = round_end - timedelta(days=28)
    latest = round_end + timedelta(days=21)
    for row in csv.DictReader(io.StringIO(data.decode('utf-8-sig'))):
        if row['target'] != TARGET or row['location'] not in LOCATIONS or row['output_type'] != 'sample':
            continue
        if date.fromisoformat(row['reference_date']) != round_end:
            raise ValueError('Unexpected reference date in submission')
        forecast_date = date.fromisoformat(row['forecast_date'])
        target_end = date.fromisoformat(row['target_end_date'])
        if not earliest <= target_end <= latest:
            continue
        if target_end.weekday() != 5 or forecast_date > round_end or forecast_date > cutoff.date():
            raise ValueError('Unexpected target or submission date')
        sample = int(row['output_type_id'])
        value = float(row['value'])
        group = groups[(forecast_date, row['location'], target_end)]
        if not math.isfinite(value) or value < 0 or sample in group:
            raise ValueError(f'Invalid or repeated trajectory sample for {row["location"]} {target_end}')
        group[sample] = value

    vintages = {}
    for (forecast_date, location, target_end), samples in groups.items():
        if set(samples) != set(range(1,101)):
            raise ValueError(f'Incomplete trajectory sample for {location} {target_end}')
        key = (location, target_end)
        if key not in vintages or vintages[key][0] < forecast_date:
            vintages[key] = (forecast_date, samples)
    return [
        {'location': location, 'location_name': LOCATIONS[location],
         'target_end_date': target_end.isoformat(), 'forecast_date': forecast_date.isoformat(),
         'horizon_weeks': (target_end - round_end).days // 7, 'samples': len(samples),
         'median': quantile(samples.values(), .5),
         'interval_90': [quantile(samples.values(), .05), quantile(samples.values(), .95)]}
        for (location,target_end),(forecast_date,samples) in sorted(vintages.items())
    ]


def build(revision, round_end, cutoff, local):
    if not re.fullmatch(r'[0-9a-f]{40}',revision) or round_end.weekday() != 5:
        raise ValueError('Use a full Hub commit SHA and a Saturday reference date.')
    def github_record(relative, filename):
        if local:
            return json.loads((local / filename).read_text())
        return json.loads(retrieve(f'{API}/{relative}'))

    commit = github_record(f'commits/{revision}', 'head.json')
    revision_time = iso_time(commit['commit']['committer']['date'])
    if commit['sha'] != revision or revision_time > cutoff:
        raise ValueError('Pinned Hub commit is later than the editorial cutoff or unverified')
    models = {}
    for model, method in MODELS.items():
        filename = f'{round_end}-{model}.csv'
        path = f'model-output/{model}/{filename}'
        history = github_record(f'commits?sha={revision}&path={path}&per_page=1', f'{model}-history.json')
        if not history:
            continue
        changed = history[0]['commit']['committer']['date']
        if iso_time(changed) > cutoff or iso_time(changed) > revision_time:
            raise ValueError(f'{model} source revision postdates the cutoff')
        data = (local / filename).read_bytes() if local else retrieve(f'{RAW}/{revision}/{path}')
        rows = summarize(data, round_end, cutoff)
        if rows:
            models[model] = {'method': method,'source_url': f'{HUB}/blob/{revision}/{path}',
                'method_url': f'{HUB}/blob/{revision}/model-metadata/{model}.yml',
                'latest_file_commit_utc': changed,'license': 'CC-BY-4.0',
                'sha256': hashlib.sha256(data).hexdigest(), 'rows': rows}
    if not models:
        raise ValueError('No selected model has data for this reference week.')
    return {'schema_version': 'ai-bdbv-hub-forecasts-v1','editorial_cutoff': cutoff.isoformat(),
        'hub_revision':revision, 'hub_revision_utc':commit['commit']['committer']['date'],
        'reference_date': round_end.isoformat(), 'target': TARGET,
        'date_basis':'Week of symptom onset, Sunday to Saturday',
        'interval_method':'90% prediction interval, empirical 5th and 95th percentiles (linear interpolation)',
        'coverage_scope':'Selected public models and locations only. Missing rows indicate unavailable model output.',
        'models': models}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision',required=True)
    parser.add_argument('--reference-date',required=True,type=date.fromisoformat)
    parser.add_argument('--editorial-cutoff',required=True,type=iso_time)
    parser.add_argument('--local',type=Path,help='Replay downloaded pinned release and GitHub metadata')
    parser.add_argument('--out',required=True,type=Path)
    args = parser.parse_args()
    evidence = build(args.revision,args.reference_date,args.editorial_cutoff,args.local)
    args.out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
