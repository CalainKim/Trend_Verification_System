"""Exercise branching from checked answers, live state, cancellation and reuse."""
import json
import sqlite3
import threading
import time
import pytest

from test_monitor_analysis import database, Client, PARAMS, CENTER, catalog
from monitor_analysis import start, fetch, resume, cancel, normalize_decision, refresh_product_matches
from monitor_questionnaire import validate_answer, response_schema, catalog as questions
from issue_analysis.store import Store


class BranchClient(Client):
    def __init__(self,conflict=False,bad_quote=False,fail_check=False):
        super().__init__();self.reject_branch=conflict;self.bad_quote=bad_quote;self.fail_check=fail_check;self.roles=[]
    def generate(self,payload,checkpoint):
        wrapper=json.loads(payload['messages'][0]['content'])
        review='questionChecks' in wrapper['output_schema']
        self.roles.append('review' if review else 'analysis')
        if self.fail_check and review:
            self.fail_check=False
            raise RuntimeError('fixture interruption')
        response=super().generate(payload,checkpoint);raw=json.loads(response['text'])
        if self.bad_quote and not review: raw['questions'][0]['citations'][0]['quote']='없는 인용'
        if review and self.reject_branch:
            raw['questionChecks'][0].update(status='conflict',reason='선행 답이 확인되지 않았습니다.')
        response['text']=json.dumps(raw)
        return response


def test_unverified_parent_cannot_support_descendants(tmp_path):
    data=tmp_path/'data';database(data)
    result=start(PARAMS,data,tmp_path/'runs',BranchClient(conflict=True),False,catalog)
    assert result['status']=='completed',result['reason']
    assert result['verdict']=='HOLD' and not result['products']
    assert all(q['status']=='unresolved' for q in result['trace'])


def test_invalid_quote_stops_before_review(tmp_path):
    data=tmp_path/'data';database(data);client=BranchClient(bad_quote=True)
    result=start(PARAMS,data,tmp_path/'runs',client,False,catalog)
    assert result['status']=='failed' and not result['products']
    assert '인용' in result['reason'] and client.roles==['analysis']


def test_manual_resume_reuses_synthesis_and_only_retries_review(tmp_path):
    data,runs=tmp_path/'data',tmp_path/'runs';database(data);client=BranchClient(fail_check=True)
    result=start(PARAMS,data,runs,client,False,catalog)
    assert result['status']=='failed'
    result=resume(result['id'],runs,client,False,catalog)
    assert result['status']=='completed',result['reason']
    assert client.roles==['analysis','review','review']
    count=len(client.roles)
    assert start(PARAMS,data,runs,client,False,catalog)['id']==result['id']
    assert len(client.roles)==count


def test_cancel_during_response_never_publishes_result(tmp_path):
    data,runs=tmp_path/'data',tmp_path/'runs';database(data)
    entered,release=threading.Event(),threading.Event()
    class BlockingClient(Client):
        def generate(self,payload,checkpoint):
            entered.set();assert release.wait(8)
            return super().generate(payload,checkpoint)
    client=BlockingClient();initial=start(PARAMS,data,runs,client,True,catalog)
    try:
        assert entered.wait(5)
        state=fetch(initial['id'],runs)
        assert state['phase']=='analysis' and state['trace']==[] and not state['products']
        assert start(PARAMS,data,runs,client,True,catalog)['id']==initial['id']
        cancel(initial['id'],runs)
    finally: release.set()
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        state=fetch(initial['id'],runs)
        if state['status']=='cancelled': break
        time.sleep(.02)
    assert state['status']=='cancelled' and state['verdict'] is None and not state['products']
    assert client.calls==1


def test_more_than_twelve_questions_and_read_only_reopening(tmp_path):
    data,runs=tmp_path/'data',tmp_path/'runs';database(data)
    class Many(Client):
        def generate(self,payload,checkpoint):
            response=super().generate(payload,checkpoint);raw=json.loads(response['text'])
            if 'questions' in raw:
                raw['questions'] += [{**raw['questions'][1],'id':f'extra{i}','parentIds':['q1']} for i in range(9)]
            response['text']=json.dumps(raw);return response
    client=Many();result=start(PARAMS,data,runs,client,False,catalog)
    assert result['status']=='completed',result['reason']
    assert len(result['trace'])==15 and client.calls==2
    for _ in range(3): fetch(result['id'],runs)
    assert client.calls==2


def test_partial_json_only_exposes_complete_objects_and_rejects_bad_edges():
    from monitor_adaptive import partial_questions, validate_questions, FAMILIES
    q=dict(id='q0',title='대상은 무엇인가?',family=FAMILIES[0],parentIds=[],selectionReason='대상 확인',summary='등록 브랜드',finding='supported',basis='dictionary',citations=[],gap='')
    body='{"questions":['+json.dumps(q)+','
    assert partial_questions(body)==[q]
    assert partial_questions(body+'{"id":"unfinished')==[q]
    assert partial_questions('{"other":"questions"}')==[]
    snap={'proofs':[]}
    assert len(validate_questions([q],snap,complete=False))==1
    for bad in ({**q,'parentIds':['q0']},{**q,'parentIds':['missing']}):
        with pytest.raises(ValueError): validate_questions([bad],snap,complete=False)
    with pytest.raises(ValueError): validate_questions([q,q],snap,complete=False)


def test_output_schema_restricts_ids_and_legacy_exact_quote_is_unambiguous():
    snap={'center':CENTER,'kind':'brand','proofs':[dict(id='E1',text='충전재가 비치는 모습이 좋다.')],'reserves':[]}
    q=next(q for q in questions() if q['id']=='QD1')
    raw=dict(center=CENTER,summary='비치는 모습의 평가',evidence=['충전재가 비치는 모습'],
             citations=[dict(id='E1',quote='충전재가 비치는 모습')],
             triggers=[dict(kind='exposure',id='E1',quote='충전재가 비치는 모습')])
    answer=validate_answer(raw,snap,q)
    assert answer['evidence'][0]['id']=='E1' and not answer['triggers']
    assert answer['discardedTriggers'][0]['kind']=='exposure'
    schema=response_schema(raw,CENTER,snap['proofs'])
    assert schema['properties']['evidence']['items']['enum']==['E1']
    assert schema['properties']['triggers']['items']['properties']['kind']['enum']


def test_item_id_is_not_an_auxiliary_feature_and_unknown_features_are_not_removed():
    snap={'conditions':{'G1':dict(item='outerwear.puffer',features={})}}
    result=normalize_decision({'application':[dict(group='G1',features=['outerwear.puffer','made_up'])]},snap)
    assert result['application'][0]['features']==['made_up']


def test_product_application_conflict_still_blocks_reference_products(tmp_path):
    data,runs=tmp_path/'data',tmp_path/'runs'
    database(data)
    class ApplicationConflict(Client):
        def generate(self,payload,checkpoint):
            response=super().generate(payload,checkpoint)
            raw=json.loads(response['text'])
            for c in raw.get('checks',[]):
                if c['subject']=='application': c.update(status='conflict',reason='적용 품목의 근거가 다릅니다.')
            response['text']=json.dumps(raw)
            return response
    result=start(PARAMS,data,runs,ApplicationConflict(),False,catalog)
    assert result['verdict']=='HOLD' and not result['products']
    with pytest.raises(ValueError): refresh_product_matches(result['id'],runs,catalog)


def test_explicit_product_repair_preserves_verdict_and_prior_result_without_model_calls(tmp_path):
    data,runs=tmp_path/'data',tmp_path/'runs'
    database(data)
    client=Client(conflict=True)
    result=start(PARAMS,data,runs,client,False,catalog)
    with Store(runs) as store:
        state=store.get(result['id'])
        state['final']['conditions']=[]
        state['final']['matching']=dict(products=[],productGroups=[],productStatus='missing_conditions')
        store.save(state)
    count=client.calls
    repaired=refresh_product_matches(result['id'],runs,catalog)
    assert repaired['verdict']==result['verdict']=='HOLD' and len(repaired['products'])==5
    assert client.calls==count
    with Store(runs) as store:
        old=store.get(result['id'])['finalRevisions'][0]['final']
        assert old['matching']['productStatus']=='missing_conditions'
    again=refresh_product_matches(result['id'],runs,catalog)
    assert again['products']==repaired['products']
