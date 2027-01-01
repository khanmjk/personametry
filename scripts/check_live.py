"""Prove the public domain serves this release, its HTML and its actual data."""
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen


def fetch(path, revision):
    url = 'https://personametry.com/' + path + '?release=' + revision
    request = Request(url, headers={'Cache-Control': 'no-cache'})
    with urlopen(request, timeout=25) as response:
        if not response.geturl().startswith('https://personametry.com/'):
            raise ValueError('Unexpected redirect')
        return response.read()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def manifest(dist, revision):
    root = Path(dist)
    files = {name: digest((root / name).read_bytes())
             for name in ('index.html', 'data/timeentries_harvest.json', 'data/timeentries.json', 'data/blog.json')}
    payload = dict(revision=revision, built=datetime.now(timezone.utc).isoformat(), files=files)
    (root / 'release.json').write_text(json.dumps(payload))


def verify(revision):
    for attempt in range(6):
        try:
            body = fetch('release.json', revision)
            if 'EXPECTED_MANIFEST' in os.environ and digest(body) != os.environ['EXPECTED_MANIFEST']:
                raise ValueError('Live manifest differs from the tested artifact')
            remote = json.loads(body)
            if remote['revision'] != revision:
                raise ValueError('Pages still serves a different revision')
            for path in ('index.html', 'data/timeentries_harvest.json', 'data/timeentries.json', 'data/blog.json'):
                if digest(fetch(path, revision)) != remote['files'][path]:
                    raise ValueError(f'Mismatched live bytes for {path}')
            print('Verified production HTML and datasets for', revision)
            return
        except (ValueError, KeyError, OSError) as exc:
            if attempt == 5:
                raise
            print('Waiting for Pages propagation:', exc)
            time.sleep(15)


if __name__ == '__main__':
    if len(sys.argv) == 3:
        manifest(*sys.argv[1:])
    else:
        verify(sys.argv[1])
