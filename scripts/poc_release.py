"""Freeze eligible local evidence and serve an isolated PoC.

Source archives are opened read-only. Generated data, detections, execution and
review stores live in a new release directory. No synthetic evidence is imported.
"""
import argparse
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / 'private/poc-20261205'
POLICY = 'poc-fashion-observed-20261204-v1'
KST = timezone(timedelta(hours=9))
SOURCE_RULES = {
    'ootdkorea': dict(url='https://www.ootdkorea.com/', evidence='공식 페이지의 최신 OOTD와 착장 상품 피드. /feed/ 원문만 사용.', comments='기존 보관분만 사용. 전체 댓글 미확보.'),
    'ssf_diver': dict(url='https://m.ssfshop.com/community/style', evidence='기존 수집기의 community/style 착장 경로와 보관된 상품 착장 원문. 사이트 전체는 제외.', comments='기존 보관분만 사용. 댓글 완전성 미확인.'),
    'dcinside': dict(url='https://gall.dcinside.com/mgallery/board/lists/?id=mf', evidence='공식 목록 제목 남자패션 갤러리. id=mf 게시물과 보관된 답글만 사용.', comments='보관된 원글의 답글은 태그 유무와 관계없이 유지. 기간 전체 수집은 아님.'),
    'eomisae': dict(url='https://eomisae.co.kr/pot', evidence='공식 패션후기 게시판. 자유게시판 /fe/ 등 다른 게시판은 제외.', comments='보관된 패션후기 원글과 답글만 사용. 전체 댓글 미확보.'),
    'musinsa_purchase_review': dict(url='https://www.musinsa.com/review/', evidence='기존 의류 상품 패널의 구매 후기. 저장된 품목 연결이 있는 후기 원문만 사용.', comments='상품 패널에서 확보한 후기만 사용. 전체 상품과 전체 후기의 분모 아님.'),
}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf8')


def eligible(row):
    if row.get('provenance') != 'observed':
        return False
    source = row.get('source', '').removesuffix('_comment')
    u = urlsplit(row.get('url', ''))
    if u.scheme not in ('https', 'http') or u.username or u.password:
        return False
    if source == 'ootdkorea':
        return u.hostname in ('www.ootdkorea.com', 'ootdkorea.com') and bool(re.fullmatch(r'/feed/\d+/?', u.path))
    if source == 'ssf_diver':
        return u.hostname in ('m.ssfshop.com', 'www.ssfshop.com') and bool(re.fullmatch(r'/community/style/[A-Za-z0-9]+/?', u.path))
    if source == 'dcinside':
        return u.hostname == 'gall.dcinside.com' and u.path.rstrip('/') == '/mgallery/board/view' and parse_qs(u.query).get('id') == ['mf']
    if source == 'eomisae':
        return u.hostname == 'eomisae.co.kr' and bool(re.fullmatch(r'/pot/\d+/?', u.path))
    if source == 'musinsa_purchase_review':
        return u.hostname == 'www.musinsa.com' and bool(re.fullmatch(r'/review/\d+/?', u.path)) and bool(row.get('hits'))
    return False


def read_db(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)


def freeze_corpus(output):
    original = ROOT/'private/local_demo/valid_corpus'
    metadata = json.loads((original/'manifest.json').read_text(encoding='utf8'))
    accepted, excluded = [], Counter()
    with closing(read_db(original/'records.sqlite3')) as db:
        stored = dict(db.execute('SELECT key,value FROM metadata'))
        if stored['sha256'] != metadata['sha256']:
            raise ValueError('Source corpus and manifest differ')
        for (payload,) in db.execute('SELECT payload FROM records ORDER BY rowid'):
            row = json.loads(payload)
            if eligible(row):
                accepted.append(row)
            else:
                excluded[row.get('source', 'unknown')] += 1
    if not accepted:
        raise ValueError('No eligible observed evidence')
    folder = output/'corpus'
    folder.mkdir()
    raw = ''.join(json.dumps(r, ensure_ascii=False, separators=(',', ':'))+'\n' for r in accepted).encode()
    (folder/'records.jsonl').write_bytes(raw)
    result = dict(total=len(accepted), observed=len(accepted), synthetic=0,
        range=[min(r['day'] for r in accepted), max(r['day'] for r in accepted)],
        sha256=sha256(raw).hexdigest(), readerVersion=metadata['readerVersion'],
        readingPolicy='frozen-stored-readings-no-new-inference', pocRelease=POLICY,
        sources=dict(Counter(r['source'] for r in accepted)), excludedSources=dict(excluded),
        originManifestSha256=sha256((original/'manifest.json').read_bytes()).hexdigest(),
        eligibility='허용한 패션 출처의 기존 품목-특징 판독 원문. 탐색 표본이며 기본 표본 분모로 사용하지 않음.')
    dump(folder/'manifest.json', result)
    return result, accepted


def freeze_discovery(output):
    from discovery.store import Store
    from discovery.detector import detect
    origin = ROOT/'private/discovery/signals.sqlite3'
    with closing(read_db(origin)) as old, Store(output/'discovery.sqlite3') as new:
        selected, excluded = {}, Counter()
        for row in old.execute('SELECT id,source_key,day,first_observed_at,payload FROM documents'):
            record = json.loads(row[-1])
            if eligible(record):
                selected[row[0]] = row
            else:
                excluded[record.get('source', 'unknown')] += 1
        runs = {r[0]: json.loads(r[1]) for r in old.execute('SELECT id,payload FROM collection_runs')}
        membership = [(rid, did) for rid, did in old.execute('SELECT run_id,document_id FROM run_documents') if did in selected]
        counts = Counter(rid for rid, _ in membership)
        for rid, count in counts.items():
            run = runs[rid]
            run.update(documents=count, releasePolicy=POLICY)
            # Restriction never upgrades an incomplete archive to a census.
            run.update(coverageComplete=False, samplingTrack='exploration')
            run['missing'] = list(dict.fromkeys(run.get('missing', [])+['release_of_existing_exploration_not_period_census']))
            new.db.execute('INSERT INTO collection_runs VALUES(?,?)', (rid, json.dumps(run, ensure_ascii=False)))
        new.db.executemany('INSERT INTO documents VALUES(?,?,?,?,?)', selected.values())
        new.db.executemany('INSERT INTO run_documents VALUES(?,?)', membership)
        new.db.executemany('INSERT INTO readings VALUES(?,?,?)',
            (r for r in old.execute('SELECT document_id,version,payload FROM readings') if r[0] in selected))
        new.db.commit()
        last = max(r[2] for r in selected.values() if r[2])
        first = str(date.fromisoformat(last)-timedelta(days=6))
        detection = detect(new, first, last, 'observed')
        dump(output/'discovery-result.json', detection)
        return dict(documents=len(selected), sources=dict(Counter(json.loads(r[-1])['source'] for r in selected.values())),
            excludedSources=dict(excluded), selectedWindow=dict(start=first, end=last),
            detectionRunId=detection['id'], candidates=len(detection['candidates']),
            statuses=dict(Counter(c['status'] for c in detection['candidates'])))


def prepare(output):
    output = output.resolve()
    if not output.is_relative_to(ROOT/'private'):
        raise ValueError('Release output must be inside project/private')
    if output.exists():
        raise ValueError('Release already exists. Use a new output directory; archives are never overwritten.')
    output.mkdir(parents=True)
    corpus, rows = freeze_corpus(output)
    discovery = freeze_discovery(output)
    from poc_candidates import build_candidates
    candidates = build_candidates(output/'public', rows, corpus)
    dump(output/'source-policy.json', dict(version=POLICY, checkedOn='2026-12-04', rules=SOURCE_RULES,
        selection='기존 보관 자료를 출처와 정확한 원문 URL로 선별. 신규 네트워크 수집 없음.',
        sampling='exploration', commentInheritance='topic_only_no_attribute_or_sentiment_copy'))
    dump(output/'manifest.json', dict(version=POLICY, deadlineKst='2026-12-05',
        createdAt=datetime.now(KST).isoformat(), corpus=corpus, discovery=discovery,
        candidates=candidates,
        searchIndicators=dict(google_api='deferred', naver_api='deferred', reason='외부 검색 API를 PoC 완성의 선행 조건으로 두지 않음'),
        externalCalls=0, preservedArchives=True, status='local_observed_snapshot_ready'))
    return json.loads((output/'manifest.json').read_text(encoding='utf8'))


def environment(output):
    output = output.resolve()
    manifest = json.loads((output/'manifest.json').read_text(encoding='utf8'))
    if manifest['version'] != POLICY or manifest['corpus']['synthetic']:
        raise ValueError('Invalid release manifest')
    return {**os.environ, 'REVIEW_PYTHON':sys.executable,
        'REASONING_API_SETTINGS_ROOT':str(output/'gemini'),
        'ISSUE_ANALYSIS_RATE_LIMIT_DB':str(output/'gemini/project-quota.sqlite3'),
        'REACTION_CORPUS_DIR':str(output/'corpus'), 'DISCOVERY_DB':str(output/'discovery.sqlite3'),
        'CANDIDATE_PUBLIC_ROOT':str(output/'public'), 'ISSUE_ANALYSIS_DB':str(output/'analysis.sqlite3'),
        'REACTION_READINGS_DB':str(output/'common-model-readings.sqlite3'),
        'PRODUCT_MATCHING_INPUT_DIRECTORY':str(output/'matching-inputs'),
        'REACTION_COMMENTS_DB':str(output/'comments.sqlite3'), 'REVIEW_REGISTRY_FILE':str(output/'registry.json')}


def validate(output):
    """Check immutable inputs and record code-only diagnostics, never an LLM run."""
    from issue_analysis.candidate import catalog, prepare as prepare_candidate
    from issue_analysis.candidate_metrics import aggregate, decisions
    output = output.resolve()
    metadata = json.loads((output/'corpus/manifest.json').read_text(encoding='utf8'))
    raw = (output/'corpus/records.jsonl').read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    if sha256(raw).hexdigest()!=metadata['sha256'] or len(rows)!=metadata['total'] or not all(eligible(r) for r in rows):
        raise ValueError('Release evidence failed integrity or source policy')
    with closing(read_db(output/'discovery.sqlite3')) as db:
        if not all(eligible(json.loads(r[0])) for r in db.execute('SELECT payload FROM documents')):
            raise ValueError('Discovery contains excluded evidence')
    old = os.environ.get('CANDIDATE_PUBLIC_ROOT')
    os.environ['CANDIDATE_PUBLIC_ROOT'] = str(output/'public')
    audits=[]
    try:
        for c in catalog()['candidates']:
            snapshot=prepare_candidate(dict(kind='candidate',candidateId=c['candidate_id']))
            metrics=aggregate(snapshot)
            atomic,verdict=decisions(snapshot,metrics)
            audits.append(dict(candidateId=c['candidate_id'],documents=len(snapshot['documents']),
                localRuleVerdict=verdict,atomicResults=atomic,metrics=metrics,
                semanticReviewExecuted=False,finalAnalysisExecuted=False))
    finally:
        if old is None:os.environ.pop('CANDIDATE_PUBLIC_ROOT',None)
        else:os.environ['CANDIDATE_PUBLIC_ROOT']=old
    result=dict(policy=POLICY,sourceChecksPassed=True,hashChecksPassed=True,
        corpusDocuments=len(rows),syntheticDocuments=0,externalCalls=0,
        note='저장 판독과 수집 범위를 코드로 점검한 결과. 질문별 외부 의미 검토와 최종 실행 결과는 아님.',candidates=audits)
    dump(output/'local-rule-checks.json',result)
    return result


def status(output):
    """Read current execution separately from the immutable preparation manifest."""
    from issue_analysis.llm_provider import configuration
    output = output.resolve()
    manifest = json.loads((output/'manifest.json').read_text(encoding='utf8'))
    release_candidates = {c['candidateId'] for c in manifest.get('candidates', [])}
    runs = []
    database = output/'analysis.sqlite3'
    if database.is_file():
        with closing(read_db(database)) as db:
            for (raw,) in db.execute('SELECT payload FROM runs ORDER BY rowid'):
                run = json.loads(raw)
                stored_snapshot = db.execute('SELECT payload FROM snapshots WHERE id=?', (run['snapshot_id'],)).fetchone()
                snapshot = json.loads(stored_snapshot[0])
                input_kind = snapshot.get('input', {})
                candidate_id = input_kind.get('candidate_id')
                calls = [json.loads(r[0]) for r in db.execute(
                    'SELECT c.payload FROM calls c JOIN run_calls l ON l.call_id=c.id WHERE l.run_id=?', (run['id'],))]
                runs.append(dict(runId=run['id'], status=run['status'],
                    provenance=snapshot.get('provenance'), inputKind=input_kind.get('kind'),
                    candidateId=candidate_id, documents=len(snapshot.get('documents', [])),
                    releaseCandidate=candidate_id in release_candidates and snapshot.get('provenance')=='observed',
                    provider=run['versions'].get('provider'), model=run['versions'].get('model'),
                    questionsCompleted=sum(bool(s.get('finished')) for s in run['steps']),
                    logicalCalls=len(calls), physicalAttempts=sum(c.get('attempt_count',0) for c in calls),
                    completedCalls=sum(c['status']=='complete' for c in calls), error=run.get('error'),
                    verdict=run.get('verification',{}).get('verdict') if run['status']=='complete' else None,
                    analysisUrl='/app/signals/reactions/analysis?runId='+run['id']))
    return dict(preparation=manifest, api=configuration(output/'gemini'), runs=runs,
        completedReleaseAnalyses=sum(r['status']=='complete' and r['releaseCandidate'] for r in runs),
        note='preparation은 생성 당시의 고정 기록입니다. 현재 심층 분석은 runs를 확인하세요. 연결 진단 호출은 분석 DB 집계에 포함되지 않습니다.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'validate', 'status', 'serve'])
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--port', type=int, default=4185)
    args = parser.parse_args()
    if args.action == 'prepare':
        result = prepare(args.output)
    elif args.action == 'validate':
        result = validate(args.output)
    elif args.action == 'status':
        result = status(args.output)
    else:
        print(f'PoC: http://127.0.0.1:{args.port}/app/signals/reactions', flush=True)
        return subprocess.call(['node', str(ROOT/'scripts/preview_signals.mjs'), str(args.port)], cwd=ROOT, env=environment(args.output))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
