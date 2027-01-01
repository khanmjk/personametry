"""Validate snapshots before deployment. Only these fields may reach Pages."""
import argparse
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
HARVEST = 'timeentries_harvest.json'
QUICKSIGHT = 'timeentries.json'
COLUMNS = ('date', 'year', 'month', 'day', 'dayOfWeek', 'monthName', 'monthNum',
           'weekNum', 'typeOfDay', 'normalisedTask', 'metaWorkLife',
           'prioritisedPersona', 'personaTier2', 'hours', 'startedAt', 'endedAt')


def project(data, *, today=None):
    from harvest_to_json import PERSONA_MAPPING
    rows, meta = data['entries'], data['metadata']
    if not rows or len(rows) != meta['recordCount']:
        raise ValueError('Empty dataset or incorrect record count')
    ids, safe_rows = set(), []
    for i, row in enumerate(rows):
        day = date.fromisoformat(row['date'])
        hours = row['hours']
        if (type(hours) not in (float, int) or not math.isfinite(hours) or hours < 0
                or (row['year'], row['month'], row['day']) != (day.year, day.month, day.day)
                or row['normalisedTask'] not in PERSONA_MAPPING
                or PERSONA_MAPPING[row['normalisedTask']] != row['prioritisedPersona']):
            raise ValueError(f'Invalid hours, date or persona at row {i}')
        if row.get('external_id'):
            key = str(row['external_id'])
            if key in ids:
                raise ValueError(f'Duplicate Harvest id at row {i}')
            ids.add(key)
        safe_rows.append({k: row[k] for k in COLUMNS})
    first, last = min(r['date'] for r in rows), max(r['date'] for r in rows)
    if meta['dateRange'] != {'start': first, 'end': last}:
        raise ValueError('Snapshot date bounds disagree with records')
    datetime.fromisoformat(meta['generatedAt'])
    if today and not (today - timedelta(days=2) <= date.fromisoformat(last) <= today):
        raise ValueError(f'Latest Harvest entry {last} is stale or in the future')
    return {'metadata': {k: meta[k] for k in ('generatedAt', 'dateRange', 'recordCount', 'source')},
            'entries': safe_rows}


def prepare(dist, fresh=False):
    target = dist / 'data'
    target.mkdir(parents=True, exist_ok=True)
    today = datetime.now(ZoneInfo('Africa/Johannesburg')).date() if fresh else None
    for name in (HARVEST, QUICKSIGHT):
        source = ROOT / 'dashboard' / 'public' / 'data' / name
        if name == HARVEST and source.read_bytes() != (ROOT / 'data' / 'processed' / name).read_bytes():
            raise ValueError('Harvest snapshots differ')
        public = project(json.loads(source.read_text()), today=today if name == HARVEST else None)
        body = json.dumps(public, allow_nan=False, separators=(',', ':'))
        (target / name).write_text(body)
        meta = public['metadata']
        print(name, meta['recordCount'], meta['dateRange'], len(body), 'bytes')


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(ROOT / 'data' / 'etl'))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path)
    parser.add_argument('--fresh', action='store_true', help='Enforce the live two-day entry age limit.')
    args = parser.parse_args()
    prepare(args.dist, args.fresh)
