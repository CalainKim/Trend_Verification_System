"""Adapt frozen, observed readings to the existing candidate verification contract.

This prepares evidence, not completed LLM reviews or trend verdicts. Selection is
explicitly exploratory. No omitted corpus is promoted to a known denominator.
"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json

from issue_analysis.snapshot import dictionary, graph
from issue_analysis.candidate import VERSION

KST = timezone(timedelta(hours=9))


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf8')


def ident(*parts):
    return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:24]


def stamp(day):
    return day.isoformat()+'T00:00:00+09:00'


def published(row):
    parsed = datetime.fromisoformat((row.get('published_at') or row['day']).replace('Z', '+00:00'))
    # Archives with date-only stamps keep their recorded Korean calendar day;
    # this is a day boundary, not an inferred exact publication time.
    return parsed if parsed.tzinfo else datetime.fromisoformat(row['day']+'T00:00:00+09:00')


def build_candidates(folder, rows, corpus):
    last = date.fromisoformat(corpus['range'][1])
    current = datetime.fromisoformat(stamp(last-timedelta(days=6)))
    previous = current-timedelta(days=7)
    end = datetime.fromisoformat(stamp(last+timedelta(days=1)))
    frozen = datetime.now(KST).isoformat()
    eligible = [r for r in rows if previous <= published(r) < end and r['text'].strip()]
    counts = Counter()
    for r in eligible:
        if published(r) < current:
            continue
        for item, feature in {(h['item_id'], h['feature_id']) for h in r['hits'] if h['sentiment']=='positive'}:
            counts[(r['source'].removesuffix('_comment'), item, feature)] += 1
    selected = sorted(counts, key=lambda key:(-counts[key], key))[:3]
    folder.mkdir(parents=True)
    catalog, summary = [], []
    for source, item, feature in selected:
        bundle = 'observed-'+ident(source,item,feature,corpus['sha256'])
        cid = 'candidate-'+bundle
        destination = folder/bundle
        destination.mkdir()
        docs, rejected = [], 0
        relations = {}
        panel = 'frozen-'+source
        for row in eligible:
            if row['source'].removesuffix('_comment') != source:
                continue
            did = 'doc-'+ident(row['source'],row['record_id'])
            hits = []
            for index, h in enumerate(row['hits']):
                start, stop = h.get('start'), h.get('end')
                if type(start)!=int or type(stop)!=int or not 0<=start<stop<=len(row['text']) or row['text'][start:stop]!=h['quote']:
                    rejected += 1
                    continue
                pair = h['item_id'],h['feature_id']
                if pair not in relations:
                    target = dict(item_id=pair[0],feature_id=pair[1])
                    graph([target])
                    relations[pair] = target['relation_ids']
                hits.append(dict(id=did+'-hit-'+str(index),garment_id=pair[0],feature_id=pair[1],
                    reaction=h['sentiment'],status='ambiguous' if h['sentiment']=='review' else 'clear',
                    start=start,end=stop,quote=h['quote'],relation_ids=relations[pair]))
            docs.append(dict(id=did,record_id=row['source']+':'+row['record_id'],
                text=row['text'],text_sha256=sha256(row['text'].encode()).hexdigest(),
                source_id=source,panel_id=panel,author_id=row.get('author_key') or None,
                origin_id=row.get('origin_id') or None,published_at=published(row).isoformat(),available_at=frozen,
                provenance='observed',eligible=any(h['item_id']==item for h in row['hits']),
                promotion=False,url=row['url'],reading=dict(status='complete' if hits else 'uncertain',
                    version=corpus['readerVersion'],hits=hits)))
        scope = dict(source_id=source,panel_id=panel,sampling_policy_id='tag-linked-exploration-v1',
            eligibility_policy_id='stored-item-link-v1',author_identity_policy='source_scoped_account',
            population_claim='observed_finite_panel',promotion_policy='exclude_identified_promotions')
        ledger = dict(periods={name:dict(**{k:scope[k] for k in ('source_id','panel_id','sampling_policy_id','eligibility_policy_id')},
            coverage='partial',reading_policy_version=corpus['readerVersion'],denominator_known=False,
            baseline_sample=False) for name in ('previous','current')})
        (destination/'documents.jsonl').write_text(''.join(json.dumps(d,ensure_ascii=False)+'\n' for d in docs),encoding='utf8')
        dump(destination/'collection-ledger.json',ledger)
        dump(destination/'manifest.json',dict(version=VERSION,files={n:sha256((destination/n).read_bytes()).hexdigest()
            for n in ('documents.jsonl','collection-ledger.json')}))
        c = dict(schema_version=VERSION,candidate_id=cid,candidate_source='manual',provenance='observed',
            claim=dict(claim_id='claim-'+bundle,kind='observed_increase',garment_id=item,feature_id=feature,
                reaction='positive',metric='eligible_author_share_delta',operator='gte',minimum_delta_share=.05),
            scope=scope,periods=dict(previous=dict(start_inclusive=previous.isoformat(),end_exclusive=current.isoformat()),
                current=dict(start_inclusive=current.isoformat(),end_exclusive=end.isoformat())),cutoff=frozen,
            snapshot=dict(snapshot_id='snapshot-'+bundle,manifest_sha256=sha256((destination/'manifest.json').read_bytes()).hexdigest(),
                ontology_version=dictionary()[1],reading_policy_version=corpus['readerVersion'],time_basis='observed_time',
                previous_coverage='partial',current_coverage='partial'),
            evidence_ref=dict(public_bundle_id=bundle,manifest_relative_path='manifest.json'),policy_version='finite-panel-v1')
        dump(destination/'candidate.json',c)
        catalog.append(dict(public_bundle_id=bundle))
        summary.append(dict(candidateId=cid,source=source,item=item,feature=feature,documents=len(docs),
            invalidStoredSpansExcluded=rejected,analysisUrl='/app/signals/reactions/analysis?candidateId='+cid,
            timestampNote='시각이나 시간대가 없는 보관 원문은 저장된 한국 날짜의 시작으로 정규화. 정확한 게시 시각이나 당시 확보 시각을 뜻하지 않음.',
            selection='고정한 최근 7일의 긍정 연결 원문 수 상위 3개. 상승을 확인한 후보가 아닌 탐색 검토 입력.',
            externalAnalysisExecuted=False))
    dump(folder/'catalog.json',catalog)
    return summary
