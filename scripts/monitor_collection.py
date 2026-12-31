"""Shared contract for refreshable, immutable public fashion snapshots."""
import argparse
from datetime import date, datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys

# Public titles can contain emoji and punctuation outside the Windows code page.
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8', errors='replace')

ROOT = Path(__file__).resolve().parents[1]
TEAM = ROOT
KST = timezone(timedelta(hours=9))
sys.path[:0] = [str(TEAM/'private/discovery/runtime'), str(TEAM/'scripts'), str(TEAM/'fashion_observations/sns_pilot')]

def now():
    return datetime.now(KST).isoformat(timespec='seconds')

def save(path, value):
    pending = path.with_suffix('.tmp')
    pending.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')), encoding='utf8')
    pending.replace(path)

def load_module(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def arguments(description, quota, *, search_terms=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--end', type=date.fromisoformat, default=datetime.now(KST).date())
    parser.add_argument('--start', type=date.fromisoformat)
    parser.add_argument('--quota', type=int, default=quota)
    if search_terms is not None:
        parser.add_argument('--terms', nargs='+', default=search_terms)
    args = parser.parse_args()
    args.start = args.start or args.end-timedelta(days=13)
    if not 0 <= (args.end-args.start).days < 42 or args.end > datetime.now(KST).date():
        parser.error('이미 게시된 자료의 1~42일 범위를 선택하세요.')
    if not 1 <= args.quota <= 50:
        parser.error('일별 원글 수는 1~50개입니다.')
    return args

class Capture:
    """Fresh per-run caches preserve earlier bytes and the first observation."""
    def __init__(self, name, args, scope):
        self.first_seen = {}
        parent = ROOT/'private/monitor'
        for path in sorted(parent.glob(name+'-*/capture.json')):
            old = json.loads(path.read_text(encoding='utf8'))
            for row in old.get('documents', []):
                ident = row.get('id') or row.get('record_id')
                at = row.get('first_observed_at') or row.get('observed_at')
                if ident and at:
                    self.first_seen.setdefault(ident, at)
        self.folder = parent/(name+'-'+datetime.now(KST).strftime('%Y%m%dT%H%M%S%f'))
        self.folder.mkdir(parents=True, exist_ok=False)
        self.scope = dict(scope, approved=True, start=str(args.start), end=str(args.end),
            registeredAt=now(), samplingMode='chronological', rootsPerDay=args.quota,
            timezone='Asia/Seoul', dataCutoff=now(), refreshPolicy='새 실행은 새 목록·본문·댓글 응답을 보존. 이전 수집본은 수정하지 않음.',
            limitation='일별 고정 개수 시간순 표본이며 전체 게시판 전수나 시장 전체가 아님. 당일은 수집 시각까지의 부분 일자.')
        save(self.folder/'scope.json', self.scope)
        self.result = dict(schemaVersion=2, scope=self.scope, documents=[], days=[], status='running', collectedAt=now())
        self.rows = {}
        self.flush()

    def add(self, rows):
        for raw in rows:
            row = dict(raw)
            ident = row.get('id') or row.get('record_id')
            if not ident:
                raise ValueError('수집 문서 원문 ID가 없습니다.')
            row['id'] = ident
            row.setdefault('record_id', ident)
            row.setdefault('provenance', 'observed')
            row.setdefault('root_id', row.get('root_post_id'))
            at = row.get('first_observed_at') or row.get('captured_comment_at') or row.get('observed_at') or now()
            row['first_observed_at'] = self.first_seen.get(ident, at)
            row['last_checked_at'] = at
            row['collection_run'] = self.folder.name
            self.rows[ident] = row

    def flush(self, status=None, error=None):
        self.result.update(documents=list(self.rows.values()), collectedAt=now())
        self.scope['dataCutoff'] = self.result['collectedAt']
        save(self.folder/'scope.json', self.scope)
        if status:
            self.result['status'] = status
        if error:
            self.result['error'] = type(error).__name__+': '+str(error)
        save(self.folder/'capture.json', self.result)

    def days(self, args):
        return [str(args.end-timedelta(days=i)) for i in range((args.end-args.start).days+1)]
