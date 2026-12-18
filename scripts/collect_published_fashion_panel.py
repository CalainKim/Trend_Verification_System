"""Reconstruct a date-stratified sample of published public fashion threads."""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys
import time
from types import SimpleNamespace
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'private/discovery/runtime'))
from bs4 import BeautifulSoup
import collect_dcinside_threads as dc


BOARD = dc.BASE + '/mgallery/board/lists/?id=mf'
SELECTION = ('남자패션 게시판에서 매일 한국시간 0시 이후 게시순으로 공개 일반글 {quota}개를 선정했다. '
             '공지·설문·삭제 글을 제외하고 내용·인기·댓글 수로 고르지 않았다. '
             '댓글과 대댓글은 모두 조회하고, 비교에는 원글 게시 후 6시간 안에 게시된 본문이 있는 답글을 포함한다.')


def write_json(path, data):
    pending = path.with_suffix('.tmp')
    pending.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf8')
    pending.replace(path)


def list_roots(client, first, last, folder):
    snapshot = folder / 'listed.json'
    if snapshot.exists():
        return json.loads(snapshot.read_text(encoding='utf8'))['roots']
    roots = {}
    for page in range(1, 1801):
        url = dc.BASE + '/mgallery/board/lists/?' + urlencode(dict(id='mf',page=page))
        response = client.request(url)
        if response is None:
            raise RuntimeError('목록 수집이 시작일 경계에 도달하지 못했습니다.')
        dates = []
        soup = BeautifulSoup(response.content,'html.parser')
        for row in soup.select('tr.ub-content.us-post'):
            num = row.select_one('.gall_num')
            timestamp = row.select_one('.gall_date[title]')
            rid = row.get('data-no','')
            if (not num or num.get_text(strip=True)!=rid or not rid.isdigit() or not timestamp
                    or row.get('data-type') in ('icon_notice','icon_survey')):
                continue
            published = datetime.fromisoformat(timestamp['title'])
            day = published.date().isoformat()
            dates.append(day)
            if first <= day <= last:
                roots[rid] = timestamp['title']
        if not dates:
            raise RuntimeError(f'일반글 게시일을 확인하지 못한 목록 {page}')
        if page == 1 or page % 20 == 0:
            print(f'list {page}: {min(dates)} / {len(roots)} listed',flush=True)
        if min(dates) < first:
            write_json(snapshot,dict(pages=page,capturedAt=dc.stamp(),roots=roots))
            print(f'list boundary {page}: {min(dates)} / {len(roots)} listed',flush=True)
            return roots
    raise RuntimeError('목록 상한 이전에 기간 경계를 찾지 못했습니다.')


class ThreadCapture:
    def __init__(self, client):
        self.client = client
        self.archive = self
        self.records = []
        self.total = None

    def save(self, record):
        self.records.append(record)

    def request(self, url, data=None, referer=None):
        response = self.client.request(url, data=data, referer=referer)
        if response is not None and not response.content.strip():
            time.sleep(8)
            response = self.client.request(url, data=data, referer=referer)
            if response is not None and not response.content.strip():
                raise RuntimeError('공개 서버가 빈 본문을 반복 반환해 수집을 멈췄습니다.')
        if response is not None and data is not None and response.content.strip():
            payload = response.json()
            if isinstance(payload,dict) and str(payload.get('total_cnt','')).isdigit():
                self.total = int(payload['total_cnt'])
        return response


def archived_thread(prior, rid):
    if prior is None:
        return None
    listing = prior.execute('SELECT status,comment_count FROM posts WHERE id=?',(rid,)).fetchone()
    if not listing or listing[0]!='complete':
        return None
    docs = [json.loads(row[0]) for row in prior.execute(
        'SELECT payload FROM records WHERE post_id=? ORDER BY id',('dcinside:mf:post:'+rid,))]
    root = next((d for d in docs if d['record_type']=='post'),None)
    if not root or listing[1]!=len(docs)-1 or not all(d.get('published_at') for d in docs):
        return None
    if datetime.fromisoformat(root['observed_at']) < datetime.fromisoformat(root['published_at'])+timedelta(hours=6):
        return None
    return docs


def capture(client, rid, prior, offline=False):
    db = client.archive.db
    old = db.execute('SELECT payload FROM verified_threads WHERE id=?',(rid,)).fetchone()
    if old:
        return 'complete',json.loads(old[0])
    cached = archived_thread(prior,rid)
    if cached is not None:
        return 'complete',cached
    if offline:
        return 'not_collected',[]
    thread = ThreadCapture(client)
    status = dc.collect_post(thread,rid)
    if status != 'complete':
        return status,[]
    seen = {r['record_id'] for r in thread.records if r['record_type']!='post'}
    if thread.total is None or len(seen)!=thread.total:
        # Keep this thread as a collection gap, never as a zero-comment thread.
        return 'comment_count_mismatch',thread.records
    db.execute('INSERT INTO verified_threads VALUES(?,?,?)',
               (rid,thread.total,json.dumps(thread.records,ensure_ascii=False)))
    db.commit()
    return status,thread.records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start',required=True,type=date.fromisoformat)
    parser.add_argument('--end',required=True,type=date.fromisoformat)
    parser.add_argument('--quota',type=int,choices=(3,12),default=12,
                        help='원문 부하에 따라 일별 3개씩 같은 범위를 먼저 수집하고 12개로 확장')
    parser.add_argument('--offline',action='store_true',help='이미 확인한 글과 댓글로 누락까지 포함한 표본 감사본 저장')
    args = parser.parse_args()
    if not 0 <= (args.end-args.start).days < 42 or args.end>datetime.now(dc.KST).date():
        parser.error('이미 게시된 자료의 1~42일 범위를 선택하세요.')
    path = ROOT / 'private/discovery'
    folder = path / f'published-mf-{args.start}-{args.end}'
    folder.mkdir(exist_ok=True,parents=True)
    archive = dc.Archive(folder)
    archive.db.execute('CREATE TABLE IF NOT EXISTS verified_threads(id TEXT PRIMARY KEY, count INTEGER, payload TEXT)')
    manifest = dict(schemaVersion=1,source='dcinside',sourceLabel='디시인사이드 남자패션',
        scopeUrl=BOARD, fashionScope=dict(approved=True,url=BOARD,reason='남자 의류·코디 전용 게시판',
        checkedAt=dc.stamp()),selectionRule=SELECTION.format(quota=args.quota), rootsPerDay=args.quota, followupHours=6,
        dataThrough=str(args.end),days=[],documents=[])
    write_json(folder/'scope.json',{k:v for k,v in manifest.items() if k not in ('days','documents')})
    prior_path = ROOT/'private/dcinside_fashion_10000/archive.sqlite3'
    prior = sqlite3.connect(prior_path.resolve().as_uri()+'?mode=ro',uri=True) if prior_path.is_file() else None
    if args.offline and not (folder/'listed.json').is_file():
        parser.error('동일한 기간의 목록이 아직 저장되지 않았습니다.')
    client = SimpleNamespace(archive=archive) if args.offline else dc.Client(archive,2)
    roots = list_roots(client,str(args.start),str(args.end),folder)
    groups = defaultdict(list)
    for rid, timestamp in sorted(roots.items(),key=lambda pair:(pair[1],int(pair[0]))):
        groups[timestamp[:10]].append(rid)
    # Secure the requested two weeks before expanding the reference history.
    days = [args.start+timedelta(days=n) for n in range((args.end-args.start).days+1)]
    days.sort(key=lambda day:(day < args.end-timedelta(days=13), day))
    for day_value in days:
        day = str(day_value)
        chosen,missing = [],Counter()
        records = []
        for rid in groups[day]:
            if len(chosen)+missing['not_collected']>=manifest['rootsPerDay']:
                break
            status, docs = capture(client,rid,prior,args.offline)
            if status=='not_collected':
                missing[status]+=1
                continue
            if status in ('unavailable','no_public_text'):
                missing[status]+=1
                continue
            if status != 'complete' and status != 'comment_count_mismatch':
                missing[status]+=1
                break
            if status=='comment_count_mismatch':
                missing[status]+=1
            root_id = 'dcinside:mf:post:'+rid
            root = next((doc for doc in docs if doc['record_type']=='post'),None)
            if not root or not root['published_at'] or root['published_at'][:10]!=day:
                missing['unresolved_root']+=1
                break
            if not root['text'].strip():
                missing['no_public_text']+=1
                continue
            chosen.append(root_id)
            for doc in docs:
                if not doc['published_at'] or not doc['text'].strip() or doc.get('deleted'):
                    missing['undated' if not doc['published_at'] else 'deleted_or_media']+=1
                    continue
                records.append(dict(doc,id=doc['record_id'],root_id=root_id,
                                    first_observed_at=doc.get('captured_comment_at') or doc['observed_at']))
            if len(chosen)==manifest['rootsPerDay']:
                break
        is_complete=(len(chosen)==manifest['rootsPerDay'] and not missing['undated']
                     and not missing['comment_count_mismatch'])
        manifest['days'].append(dict(day=day,complete=is_complete,commentsComplete=is_complete,
                                     selectedRootIds=chosen,missing=dict(missing)))
        manifest['documents'].extend(records)
        print(f'{day}: roots={len(chosen)} public records={len(records)} missing={dict(missing)}',flush=True)
        manifest['collectedAt']=dc.stamp()
        write_json(folder/'progress.json',manifest)
    manifest['days'].sort(key=lambda d:d['day'])
    manifest['collectedAt']=dc.stamp()
    output = folder/f'offline-{args.quota}.json' if args.offline else path/'published-panel.json'
    write_json(output,manifest)
    print('Saved',len(manifest['documents']),'published records',flush=True)


if __name__=='__main__':
    main()
