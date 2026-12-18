"""Frozen, item-feature-valid demonstration corpus. Synthetic labels are designed, never model readings."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from functools import lru_cache
import json
import hashlib
import sqlite3
import threading
import os
from pathlib import Path
from common import ROOT

DIRECTORY = Path(os.environ.get('REACTION_CORPUS_DIR', ROOT / 'private/local_demo/valid_corpus'))
DATABASE = DIRECTORY / 'records.sqlite3'
_build_lock = threading.Lock()


@lru_cache(maxsize=1)
def manifest():
    return json.loads((DIRECTORY / 'manifest.json').read_text(encoding='utf8'))


def build_database():
    """Import the frozen corpus atomically and verify every row against its manifest."""
    metadata = manifest()
    pending = DATABASE.with_suffix('.pending.sqlite3')
    pending.unlink(missing_ok=True)
    digest = hashlib.sha256()
    counts = Counter()
    try:
        with closing(sqlite3.connect(pending)) as db:
            db.execute('CREATE TABLE records (day TEXT NOT NULL, provenance TEXT NOT NULL, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            with (DIRECTORY / 'records.jsonl').open('rb') as stream:
                for line in stream:
                    digest.update(line)
                    row = json.loads(line)
                    if row['provenance'] not in ('observed', 'synthetic'):
                        raise ValueError('Unknown corpus provenance')
                    date.fromisoformat(row['day'])
                    db.execute('INSERT INTO records VALUES (?,?,?)',
                               (row['day'], row['provenance'], line.decode('utf8').rstrip('\n')))
                    counts[row['provenance']] += 1
            if (digest.hexdigest() != metadata['sha256'] or sum(counts.values()) != metadata['total']
                    or counts['observed'] != metadata['observed']
                    or counts['synthetic'] != metadata['synthetic']):
                raise ValueError('Corpus rows do not match the manifest')
            db.execute('CREATE INDEX records_day ON records(day)')
            db.executemany('INSERT INTO metadata VALUES (?,?)',
                           [('sha256', metadata['sha256']), ('total', str(metadata['total'])),
                            ('observed', str(counts['observed'])),
                            ('synthetic', str(counts['synthetic']))])
            db.commit()
        pending.replace(DATABASE)
    finally:
        pending.unlink(missing_ok=True)


def ensure_database():
    with _build_lock:
        try:
            with closing(sqlite3.connect(DATABASE.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                saved = dict(db.execute('SELECT key,value FROM metadata'))
            if (saved.get('sha256') == manifest()['sha256']
                    and int(saved.get('total', 0)) == manifest()['total']):
                return
        except (OSError, sqlite3.Error, ValueError):
            pass
        build_database()


def database_totals():
    ensure_database()
    with closing(sqlite3.connect(DATABASE.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        saved = dict(db.execute('SELECT key,value FROM metadata'))
    return {key: int(saved[key]) for key in ('total', 'observed', 'synthetic')}


def summarize(rows, metadata):
    counts = Counter(total=0, complete=0, pending=0, processing=0, error=0,
                     unprocessed=0, review=0, noCandidates=0, observed=0, designed=0)
    daily, sources = defaultdict(Counter), defaultdict(Counter)
    for day, batch in rows.items():
        for row in batch:
            counts.update(total=1, complete=1)
            counts['designed' if row['provenance'] == 'synthetic' else 'observed'] += 1
            counts['review'] += any(h['sentiment'] == 'review' for h in row['hits'])
            daily[str(day)].update(total=1, complete=1)
            sources[row['source']].update(total=1, complete=1)
    return dict(**counts, days=dict(daily), sources=dict(sources), processingComplete=True,
                models={'mode':'demo', 'version':metadata['sha256'],
                        'policy':metadata.get('readingPolicy', 'explicit-synthetic-design')},
                revision=metadata['sha256'][:16], reviewExamples=[], corpus=metadata)


def snapshot(start, end):
    ensure_database()
    rows = defaultdict(list)
    with closing(sqlite3.connect(DATABASE.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        for day, payload in db.execute('SELECT day,payload FROM records WHERE day BETWEEN ? AND ?',
                                       (str(start), str(end))):
            rows[date.fromisoformat(day)].append(json.loads(payload))
    return rows, summarize(rows, manifest())
