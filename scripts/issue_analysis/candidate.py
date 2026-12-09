"""Server allowlisted public candidate bundles. No oracle or arbitrary path access."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re

from .snapshot import ROOT
from trend_poc.review import digest
from reasoning_evidence import graph, dictionary
from common import VOCAB, ITEMS
from detail_flow import valid_link

VERSION = 'candidate-verification-v1'
POLICIES = {'finite-panel-v1': dict(minimum_authors=3, minimum_origins=2,
    identity='source_scoped_account', duplicate='same_author_once_per_period',
    origin='recorded_root_not_statistical_independence')}


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError('invalid_timestamp')
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ValueError('invalid_timestamp') from None
    if result.tzinfo is None:
        raise ValueError('timezone_required')
    return result


def schema_check(value, schema, root):
    """Validate the vocabulary used by the checked-in v1 schema without an SDK."""
    if '$ref' in schema:
        schema = root['$defs'][schema['$ref'].split('/')[-1]]
    kind = schema.get('type')
    valid = {'object': isinstance(value, dict), 'string': isinstance(value, str),
             'number': type(value) in (int, float) and math.isfinite(value)}
    if kind and not valid.get(kind, False):
        raise ValueError('candidate_schema_type')
    if 'const' in schema and value != schema['const'] or 'enum' in schema and value not in schema['enum']:
        raise ValueError('candidate_schema_value')
    if kind == 'object':
        if set(schema.get('required', [])) - set(value) or (schema.get('additionalProperties') is False and set(value)-set(schema['properties'])):
            raise ValueError('candidate_schema_fields')
        for k, v in value.items():
            schema_check(v, schema['properties'][k], root)
    if kind == 'string':
        if len(value) < schema.get('minLength', 0) or len(value) > 1000:
            raise ValueError('candidate_schema_string')
        if schema.get('pattern') and not re.fullmatch(schema['pattern'], value):
            raise ValueError('candidate_schema_pattern')
        if schema.get('format') == 'date-time':
            timestamp(value)
    if kind == 'number' and (value <= schema.get('exclusiveMinimum', -math.inf) or value > schema.get('maximum', math.inf)):
        raise ValueError('candidate_schema_number')


def validate_contract(candidate):
    schema = json.loads((ROOT/'docs/local-poc/candidate-verification-v1/candidate.schema.json').read_text(encoding='utf8'))
    schema_check(candidate, schema, schema)
    synthetic = candidate['provenance'] == 'synthetic'
    if candidate['snapshot']['time_basis'] != ('synthetic_virtual_time' if synthetic else 'observed_time') or candidate['candidate_source'] == 'synthetic_experiment' and not synthetic:
        raise ValueError('candidate_time_basis')
    p, c = candidate['periods']['previous'], candidate['periods']['current']
    if not timestamp(p['start_inclusive']) < timestamp(p['end_exclusive']) <= timestamp(c['start_inclusive']) < timestamp(c['end_exclusive']) <= timestamp(candidate['cutoff']):
        raise ValueError('candidate_period_order')
    if candidate['policy_version'] not in POLICIES:
        raise ValueError('unsupported_policy_version')
    safe_id(candidate['evidence_ref']['public_bundle_id'])
    if candidate['evidence_ref']['manifest_relative_path'] != 'manifest.json':
        raise ValueError('only_registered_public_manifest_allowed')
    return candidate


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,100}', value):
        raise ValueError('invalid_public_bundle_id')
    return value


def public_root():
    return Path(os.environ.get('CANDIDATE_PUBLIC_ROOT', ROOT/'private/local_demo/candidate_verification/public')).resolve()


def read_public(root, relative):
    path = (root/relative).resolve()
    if not path.is_relative_to(root.resolve()) or any(p.lower() in ('oracle', 'sealed-predictions') for p in path.relative_to(root.resolve()).parts):
        raise ValueError('public_path_escape')
    if not path.is_file() or path.stat().st_size > 32_000_000:
        raise ValueError('public_file_missing_or_too_large')
    return path.read_bytes()


def catalog():
    root = public_root()
    if not (root/'catalog.json').is_file():
        return dict(contract_version=VERSION, candidates=[], note='서버에 등록된 공개 후보가 없습니다.')
    entries = json.loads(read_public(root, 'catalog.json'))
    result = []
    for index,entry in enumerate(entries):
        bundle = safe_id(entry['public_bundle_id'])
        c = validate_contract(json.loads(read_public(root, bundle+'/candidate.json')))
        if c['evidence_ref']['public_bundle_id'] != bundle:
            raise ValueError('catalog_bundle_mismatch')
        result.append(dict(candidate_id=c['candidate_id'], label=VOCAB.get(c['claim']['feature_id'], {}).get('label', c['claim']['feature_id'])+' / 후보 '+str(index+1),
            provenance=c['provenance'], candidate_source=c['candidate_source'], claim=c['claim'], periods=c['periods'], scope=c['scope']))
    if len({c['candidate_id'] for c in result}) != len(result):
        raise ValueError('duplicate_catalog_candidate')
    return dict(contract_version=VERSION, candidates=result)


def prepare(body):
    if set(body)-{'kind', 'candidate_id', 'candidateId', 'candidate', 'reactionFilter'}:
        raise ValueError('candidate_request_fields')
    root = public_root()
    entries = json.loads(read_public(root, 'catalog.json'))
    allowed = {safe_id(e['public_bundle_id']) for e in entries}
    if 'candidate' in body:
        c = validate_contract(body['candidate'])
        bundle = c['evidence_ref']['public_bundle_id']
        if bundle not in allowed:
            raise ValueError('unregistered_public_bundle')
    else:
        ident = body.get('candidate_id', body.get('candidateId'))
        found = []
        for bundle in sorted(allowed):
            value = json.loads(read_public(root, bundle+'/candidate.json'))
            if value.get('candidate_id') == ident:
                found.append(value)
        if len(found) != 1:
            raise ValueError('unknown_or_duplicate_candidate')
        c = validate_contract(found[0]); bundle = c['evidence_ref']['public_bundle_id']
    data_root = (root/bundle).resolve()
    if not data_root.is_relative_to(root):
        raise ValueError('public_path_escape')
    raw = read_public(data_root, 'manifest.json')
    if sha256(raw).hexdigest() != c['snapshot']['manifest_sha256']:
        raise ValueError('manifest_hash_mismatch')
    manifest = json.loads(raw)
    if set(manifest) != {'version', 'files'} or manifest['version'] != VERSION or set(manifest['files']) != {'documents.jsonl', 'collection-ledger.json'}:
        raise ValueError('public_manifest_fields')
    blobs = {}
    for name, expected in manifest['files'].items():
        blobs[name] = read_public(data_root, name)
        if sha256(blobs[name]).hexdigest() != expected:
            raise ValueError('public_file_hash_mismatch')
    docs = [json.loads(line) for line in blobs['documents.jsonl'].splitlines() if line.strip()]
    ledger = json.loads(blobs['collection-ledger.json'])
    validate_evidence(c, docs, ledger)
    claim = c['claim']; item, feature = claim['garment_id'], claim['feature_id']
    if item in ITEMS and feature in VOCAB and not valid_link(item,feature):
        raise ValueError('invalid_candidate_relation')
    resolved = item in ITEMS and feature in VOCAB and valid_link(item, feature)
    target = dict(id=c['candidate_id'], item_id=item, feature_id=feature,
        label=ITEMS.get(item, item)+' / '+VOCAB.get(feature, {}).get('label', feature), resolved=resolved, main=True, relation_ids=[])
    context_targets={(h['garment_id'],h['feature_id']) for d in docs for h in d['reading']['hits']}
    contexts=[dict(item_id=i,feature_id=f) for i,f in sorted(context_targets) if (i,f)!=(item,feature)]
    ontology = graph(([target] if resolved else [])+contexts) if resolved or contexts else dict(version=c['snapshot']['ontology_version'], concepts=[], relations=[])
    if c['snapshot']['ontology_version'] != dictionary()[1]:
        raise ValueError('ontology_version_mismatch')
    pool = []
    for d in docs:
        d['period'] = next((name for name,w in c['periods'].items() if timestamp(w['start_inclusive']) <= timestamp(d['published_at']) < timestamp(w['end_exclusive'])), None)
        if d['period'] is None:
            raise ValueError('document_outside_periods')
        d['body'] = d['text']
        for h in d['reading']['hits']:
            pool.append(dict(id=h['id'], kind='excerpt', document_id=d['id'], candidate_id=c['candidate_id'],
                item_id=h['garment_id'], feature_id=h['feature_id'], quote=h['quote'], start=h['start'], end=h['end'],
                context=d['text'], sentiment=h['reaction'], reading_status=h['status'], relation_ids=h['relation_ids'],
                author_id=d['author_id'], root_id=d['origin_id'], period=d['period'], day=d['published_at'][:10],
                source=d['source_id'], provenance=c['provenance'], original_sha256=d['text_sha256'], url=d['url']))
    periods = {n: dict(start=w['start_inclusive'][:10], end=(timestamp(w['end_exclusive'])-timedelta(microseconds=1)).date().isoformat(),
        coverage=c['snapshot'][n+'_coverage']) for n,w in c['periods'].items()}
    snapshot = dict(version=VERSION, input=dict(kind='candidate', candidate_id=c['candidate_id']), contract=c,
        policy=POLICIES[c['policy_version']], ledger=ledger, documents=docs, ontology=ontology, candidates=[target],
        evidence_pool=pool, periods=periods, provenance=c['provenance'], cutoff=c['cutoff'],candidate=c,label=target['label'],
        corpus=dict(documents=docs, counts=dict(collected=len(docs), issue_target=len(docs), body_available=sum(bool(d['text']) for d in docs))),
        issue=dict(label=target['label'], reasons=['고정한 유한 수집 패널의 후보 검증'], change=dict(comparable=False)),
        scope_notes=['합성 자료는 실제 관측 성과가 아닙니다.' if c['provenance']=='synthetic' else '관측한 수집 패널 안의 결과입니다.',
            '출처별 계정을 집계하며 시장 전체, 미래 지속, 매출 효과로 일반화하지 않습니다.'])
    from .stored_context import attach,excluded_source
    if c['provenance']=='observed' and any(excluded_source(d) for d in docs):
        raise ValueError('excluded_fandom_source')
    attach(snapshot)
    from .reaction_filter import attach as attach_filter
    attach_filter(snapshot, body.get('reactionFilter', 'all'))
    snapshot.pop('snapshot_sha256', None)
    snapshot['snapshot_sha256'] = digest(snapshot)
    return snapshot


def validate_evidence(c, docs, ledger):
    if not isinstance(docs, list) or len(docs) > 10000 or not isinstance(ledger, dict):
        raise ValueError('invalid_public_evidence')
    scope_keys = {'source_id','panel_id','sampling_policy_id','eligibility_policy_id'}
    if set(ledger) != {'periods'} or set(ledger['periods']) != {'previous','current'}:
        raise ValueError('invalid_ledger')
    for name, row in ledger['periods'].items():
        if set(row) != scope_keys | {'coverage','reading_policy_version','denominator_known','baseline_sample'}:
            raise ValueError('invalid_ledger_fields')
        if row['coverage'] != c['snapshot'][name+'_coverage'] or type(row['denominator_known']) != bool or type(row['baseline_sample']) != bool:
            raise ValueError('ledger_contract_mismatch')
    ids, hits = set(), set()
    relation_cache={}
    seen_records = set()
    for d in docs:
        expected = {'id','record_id','text','text_sha256','source_id','panel_id','author_id','origin_id','published_at','available_at','provenance','eligible','promotion','url','reading'}
        if set(d) != expected or not isinstance(d['text'],str) or not d['text'] or len(d['text'])>100000:
            raise ValueError('document_fields')
        for key in ('id','record_id','source_id','panel_id'):
            if not isinstance(d[key],str) or not d[key]:raise ValueError('document_identifier')
        if d['id'] in {'ledger','decision','metric-previous','metric-current','metric-delta',c['candidate_id'],c['claim']['claim_id']}:
            raise ValueError('reserved_evidence_id')
        for key in ('author_id','origin_id'):
            if d[key] is not None and (not isinstance(d[key],str) or not d[key]):raise ValueError('document_identifier')
        if d['id'] in ids or (d['source_id'],d['record_id']) in seen_records:
            raise ValueError('duplicate_document_id_or_version')
        ids.add(d['id']);seen_records.add((d['source_id'],d['record_id']))
        if d['provenance'] != c['provenance'] or any(d[k] != c['scope'][k] for k in ('source_id','panel_id')):
            raise ValueError('document_scope_mismatch')
        if d['eligible'] is not None and type(d['eligible']) != bool or type(d['promotion']) != bool:
            raise ValueError('document_eligibility')
        if sha256(d['text'].encode()).hexdigest() != d['text_sha256']:
            raise ValueError('document_hash_mismatch')
        if not timestamp(d['published_at']) <= timestamp(d['available_at']) <= timestamp(c['cutoff']):
            raise ValueError('future_evidence')
        if d['url'] and not re.match(r'^https?://', d['url']):raise ValueError('unsafe_evidence_url')
        rd=d['reading']
        if set(rd) != {'status','version','hits'} or rd['status'] not in ('complete','uncertain','unprocessed') or not isinstance(rd['hits'],list):
            raise ValueError('reading_fields')
        for h in rd['hits']:
            if set(h) != {'id','garment_id','feature_id','reaction','status','start','end','quote','relation_ids'}:
                raise ValueError('reading_hit_fields')
            if h['id'] in hits or h['id'] in ids:raise ValueError('duplicate_evidence_id')
            hits.add(h['id'])
            if h['reaction'] not in ('positive','negative','mention','review') or h['status'] not in ('clear','ambiguous'):
                raise ValueError('reading_hit_status')
            if type(h['start'])!=int or type(h['end'])!=int or not 0<=h['start']<h['end']<=len(d['text']) or d['text'][h['start']:h['end']]!=h['quote']:
                raise ValueError('fabricated_quote')
            if h['garment_id'] not in ITEMS or h['feature_id'] not in VOCAB or not valid_link(h['garment_id'],h['feature_id']):
                raise ValueError('invalid_reading_relation')
            key=(h['garment_id'],h['feature_id'])
            if key not in relation_cache:
                target=dict(item_id=h['garment_id'],feature_id=h['feature_id']);graph([target]);relation_cache[key]=target['relation_ids']
            if not isinstance(h['relation_ids'],list) or not h['relation_ids'] or not set(h['relation_ids'])<=set(relation_cache[key]):
                raise ValueError('invalid_reading_relation')
    if ids & hits:raise ValueError('duplicate_evidence_id')
