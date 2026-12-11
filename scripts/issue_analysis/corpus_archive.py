"""Read the original 100k demonstration archive for attribute questionnaires."""
from contextlib import closing
import json

from common import ROOT
from poc_release import eligible, read_db
from quality_gate import disclosure
from theme_corpus.flow import DATABASE as EXPANDED_DATABASE

CHANNEL = 'corpus-100k'
LABEL = '10만 건 원문 보관본'
DATABASE = ROOT / 'private/local_demo/valid_corpus/records.sqlite3'
EXPANDED_CHANNEL = 'corpus-150k'


def records(start, end, provenance, channel=CHANNEL):
    path = EXPANDED_DATABASE if channel==EXPANDED_CHANNEL else DATABASE
    if not path.is_file():
        raise ValueError('선택한 원문 보관본을 찾을 수 없습니다.')
    with closing(read_db(path)) as db:
        for payload, in db.execute(
                'SELECT payload FROM records WHERE provenance=? AND day BETWEEN ? AND ? ORDER BY day,rowid',
                (provenance, start, end)):
            row = json.loads(payload)
            if row['provenance'] != provenance or (provenance == 'observed' and not eligible(row)):
                continue
            row['id'] = row['source'] + ':' + row['record_id']
            row['root_id'] = row['origin_id']
            row['reading']['disclosed'] = bool(disclosure(row['text']))
            yield row
