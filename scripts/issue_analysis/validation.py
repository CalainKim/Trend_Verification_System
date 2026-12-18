"""Deterministic validation, explicitly separate from model entailment review."""
import math


def obj(value,keys):
    if not isinstance(value,dict) or set(value)!=set(keys.split()):raise ValueError('output_fields')


def array(value,limit=20):
    if not isinstance(value,list) or len(value)>limit:raise ValueError('output_list')
    return value


def string(value,limit=2000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:raise ValueError('output_text')


def refs(value,allowed,required=False):
    array(value,100)
    if required and not value or any(not isinstance(x,str) or x not in allowed for x in value):raise ValueError('unknown_reference')


def route(value,context,allowed,can_finish):
    obj(value,'next_question_id selection_reason evidence_ids resolves')
    if value['next_question_id'] not in allowed+(['FINISH'] if can_finish else []):raise ValueError('ineligible_question_or_early_finish')
    string(value['selection_reason']);refs(value['evidence_ids'],{e['id'] for e in context['evidence']})
    refs(value['resolves'],{x['id'] for x in context.get('unresolved',[])})
    return value


def answer(value,context,question_id):
    obj(value,'question_id status claims counterevidence limitations unresolved')
    if value['question_id']!=question_id or value['status'] not in ('answered','bounded','insufficient'):raise ValueError('question_status')
    evidence={e['id']:e for e in context['evidence']};relations={r['id']:r for r in [*context['ontology']['relations'],*context.get('observed_relations',[])]}
    candidates={c['id'] for c in context['candidates']};seen=set()
    for claim in array(value['claims'],8):
        obj(claim,'id kind text candidate_ids period evidence_ids relation_ids citations metrics')
        string(claim['id'],80)
        if claim['id'] in seen or not claim['id'].startswith(question_id+'-'):raise ValueError('duplicate_or_unscoped_claim')
        seen.add(claim['id'])
        periods={'current','previous','comparison','all'}
        if any(e.get('period')=='older' for e in evidence.values()):periods.add('older')
        if claim['kind'] not in ('fact','interpretation') or claim['period'] not in periods:raise ValueError('claim_scope')
        string(claim['text']);refs(claim['candidate_ids'],candidates,True);refs(claim['evidence_ids'],evidence,True);refs(claim['relation_ids'],relations)
        for eid in claim['evidence_ids']:
            e=evidence[eid]
            if e.get('candidate_id') and e['candidate_id'] not in claim['candidate_ids']:raise ValueError('wrong_candidate_evidence')
            if claim['period'] in ('current','previous','older') and e.get('period') not in (claim['period'],None):raise ValueError('wrong_period_evidence')
        for rid in claim['relation_ids']:
            target_relation=any(rid in c['relation_ids'] for c in context['candidates'] if c['id'] in claim['candidate_ids'])
            source_relation=any(rid in evidence[eid].get('relation_ids',[]) for eid in claim['evidence_ids'])
            if not (target_relation or source_relation):raise ValueError('wrong_candidate_relation')
        for citation in array(claim['citations'],12):
            obj(citation,'evidence_id quote');eid=citation['evidence_id']
            if eid not in claim['evidence_ids'] or evidence[eid]['kind']!='excerpt':raise ValueError('wrong_quote_reference')
            string(citation['quote'])
            if citation['quote'] not in evidence[eid]['quote']:raise ValueError('fabricated_quote')
        for metric in array(claim['metrics'],12):
            obj(metric,'fact_id value');fid=metric['fact_id']
            if fid not in claim['evidence_ids'] or evidence[fid]['kind']!='fact':raise ValueError('wrong_metric')
            actual,expected=metric['value'],evidence[fid]['value']
            if actual!=expected or (isinstance(actual,bool) or isinstance(expected,bool)) and type(actual)!=type(expected):raise ValueError('wrong_metric')
        # Numbers in prose still require semantic verification; no regex pretends to prove entailment.
    for x in array(value['counterevidence'],6):
        obj(x,'text evidence_ids');string(x['text']);refs(x['evidence_ids'],evidence,True)
    for x in array(value['limitations'],8):string(x)
    for x in array(value['unresolved'],8):
        obj(x,'id text action');string(x['id'],80);string(x['text'])
        if not x['id'].startswith(question_id+'-'):raise ValueError('unscoped_unresolved_id')
        if x['action'] not in ('expand_context','more_examples','related_items','earlier_archive','none'):raise ValueError('unapproved_tool')
    return value


def semantic(value,claims,context):
    obj(value,'checks overall_note')
    evidence={e['id'] for e in context['evidence']};ids={c['id'] for c in claims};seen=set()
    for check in array(value['checks'],20):
        obj(check,'claim_id verdict reason evidence_ids')
        if check['claim_id'] not in ids or check['claim_id'] in seen:raise ValueError('semantic_claim_ids')
        seen.add(check['claim_id'])
        if check['verdict'] not in ('supported','contradicted','insufficient'):raise ValueError('semantic_verdict')
        string(check['reason']);refs(check['evidence_ids'],evidence,True)
        if check['verdict']=='supported':
            claim=next(c for c in claims if c['id']==check['claim_id'])
            if claim.get('evidence_ids') and not set(check['evidence_ids'])<=set(claim['evidence_ids']):raise ValueError('semantic_unattached_evidence')
    if seen!=ids:raise ValueError('semantic_coverage')
    string(value['overall_note']);return value


def synthesis(value,verified):
    obj(value,'summary findings interpretations limitations next_actions')
    string(value['summary']);ids={c['id'] for c in verified}
    for field in ('findings','interpretations'):
        for item in array(value[field],12):
            obj(item,'text claim_ids');string(item['text']);refs(item['claim_ids'],ids,True)
            if field=='findings' and any(c['kind']!='fact' for c in verified if c['id'] in item['claim_ids']):raise ValueError('hypothesis_as_fact')
    for field in ('limitations','next_actions'):
        for x in array(value[field],12):string(x)
    return value
