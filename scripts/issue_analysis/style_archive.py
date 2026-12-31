"""Read the saved SSF Diver outfit section as a retrospective exploration panel."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from common import ROOT

CHANNEL = 'ssf-style-archive'
LABEL = '세사패 다이버 착장 보관본'
NOTE = '게시일로 조회한 세사패 다이버 착장 검색 표본입니다. 사이트 전체의 관심 증가나 당시 감지 시점은 판단할 수 없습니다.'


def path():
    return Path(os.environ.get('SSF_STYLE_ARCHIVE', ROOT / 'private/community_threads/originals.sqlite3'))


def records(start, end):
    archive = path()
    if not archive.is_file():
        raise ValueError('세사패 다이버 착장 보관본이 없습니다.')
    with closing(sqlite3.connect(archive.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("""
            SELECT id, record_id, root_id, parent_id, kind AS record_type, text, source,
                   day, author_key, url, observed_at AS first_observed_at, published_at
            FROM records WHERE source='ssf_diver' AND url LIKE 'https://m.ssfshop.com/community/style/%'
              AND day BETWEEN ? AND ? ORDER BY day, id
        """, (start, end)):
            yield dict(row, provenance='observed', reading={'status':'unprocessed', 'hits':[]})
