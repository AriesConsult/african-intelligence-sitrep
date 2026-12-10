#!/usr/bin/env python3
"""Build the newest eligible public Hub round for the bulletin forecast branch."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError

from build_hub_forecast_evidence import API, MODELS, build, retrieve

EVIDENCE_BRANCH = 'bulletin-forecast-evidence'


def select_round(paths, today):
    eligible = Counter()
    for model in MODELS:
        pattern = re.compile(r'model-output/' + re.escape(model) + r'/(\d{4}-\d{2}-\d{2})-' + re.escape(model) + r'\.csv')
        for path in paths:
            match = pattern.fullmatch(path)
            if match:
                day = date.fromisoformat(match[1])
                if day.weekday() == 5 and today - timedelta(days=6) <= day <= today + timedelta(days=6):
                    eligible[day] += 1
    return max((day for day, count in eligible.items() if count >= 2), default=None)


def main():
    out = Path(sys.argv[1])
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    commit = json.loads(retrieve(f'{API}/commits/main'))
    sha = commit['sha']
    listing = json.loads(retrieve(f'{API}/git/trees/{sha}?recursive=1'))
    if listing.get('truncated'):
        raise ValueError('Hub release tree was truncated')
    paths = [row['path'] for row in listing['tree'] if row['type'] == 'blob']
    round_end = select_round(paths, stamp.date())
    if round_end is None:
        print('No eligible Hub round is available.')
        return
    repo = os.environ['GITHUB_REPOSITORY']
    raw = f'https://raw.githubusercontent.com/{repo}/{EVIDENCE_BRANCH}/{round_end}.json'
    try:
        retrieve(raw)
    except HTTPError as error:
        if error.code != 404:
            raise
    else:
        print(f'{round_end} is already archived.')
        return
    evidence = build(sha, round_end, stamp, None)
    national = Counter(row['target_end_date'] for m in evidence['models'].values() for row in m['rows']
                       if row['location'] == 'CD' and row['horizon_weeks'] in (1, 2, 3))
    if not any(n >= 2 for n in national.values()):
        raise ValueError('Fewer than two national models share a future target week.')
    out.mkdir(parents=True, exist_ok=True)
    (out / f'{round_end}.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Prepared {round_end} with {len(evidence["models"])} models at {sha}.')


if __name__ == '__main__':
    main()
