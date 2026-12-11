"""Local transport injection exercises review, persistence, matching gates and collection scope."""
import json
from pathlib import Path
import sqlite3
import sys

import pytest

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
from monitor_api import issues
from monitor_index import SCHEMA
from monitor_analysis import start, fetch, history, category_products
from monitor_products import diverse, SHELL_PROOF, concept_proof
from monitor_collection_profiles import prepare_tables,register

CENTER='brand:살로몬'
ITEM='outerwear.puffer'
PARAMS=dict(center=CENTER,dataset='panel',start='2026-12-07',end='2026-12-07')


def database(path,coverage=True):
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO monitor_meta VALUES(1,'fixture','{}')")
        db.executemany('INSERT INTO monitor_nodes VALUES(?,?,?)',[(CENTER,'살로몬','brand'),(ITEM,'패딩','item'),('expression:X','X','person')])
        for d in range(5,8):
            day=f'2026-12-0{d}'
            db.execute('INSERT INTO monitor_coverage VALUES(?,?,?)',('panel',day,int(coverage)))
            for i in range(8):
                key=f'{d}-{i}'
                db.execute('INSERT INTO monitor_documents VALUES(?,?,?,?,?,?)',(key,'panel',day,'board',key,'살로몬 패딩이 좋다.'))
                db.execute('INSERT INTO monitor_origins VALUES(?,?,?,?,?,?,?)',(key,f'a{i}',key,'post',None,None,'fixture'))
                if i>=d-4: continue
                db.execute('INSERT INTO monitor_reactions VALUES(?,?,?,?)',(key,CENTER,'positive','[["positive",0,8]]'))
                db.execute('INSERT INTO monitor_reactions VALUES(?,?,?,?)',(key,'expression:X','mention','[["mention",0,3]]'))
                db.execute('INSERT INTO monitor_claims VALUES(?,?,?,?,?,?,?,?,?)',(key,key,ITEM,CENTER,'g',ITEM,'has_brand',0,6))


class Client:
    provider='claude'
    model='fixture-test'
    def __init__(self,verdict='CONFIRM',conflict=False,wrong=False,scope='entire_collection'):
        self.calls=0
        self.verdict,self.conflict,self.wrong,self.scope=verdict,conflict,wrong,scope

    def generate(self,payload,checkpoint):
        self.calls+=1
        request=json.loads(payload['messages'][0]['content'])
        result=dict(center='wrong' if self.wrong else CENTER,summary='고정된 검증 입력',evidence=['E1'])
        schema=request['output_schema']
        if 'citations' in schema:
            result.update(citations=[dict(id='E1',quote='좋다')],triggers=[])
        if 'status' in schema:
            result.update(status='supported',reason='원문의 평가 대상과 인용이 일치합니다.')
        if 'verdict' in schema:
            result.update(verdict=self.verdict,claim='선택 기간 패널의 관심량 변화',claimScope=self.scope,claimKind='growth',
                          consumerSignal='supported',signalEvidence=[dict(id='E1',quote='좋다')],
                          limitations='판매 자료 없음',falsifier='중복 원글이 확인되면 변경',opposingEvidence=['E1'],
                          application=[dict(group='G1',features=[])])
        if 'questions' in schema:
            from monitor_adaptive import FAMILIES
            result['questions']=[dict(id=f'q{i}',title=f'{family}의 근거는 무엇인가?',family=family,parentIds=['q0'] if i else [],selectionReason='선택 이슈의 원문을 대조합니다.',summary='살로몬 패딩의 긍정 평가가 있습니다.',finding='supported',basis='documents',citations=[dict(id='E1',quote='좋다')],gap='') for i,family in enumerate(FAMILIES)]
        if 'questionChecks' in schema:
            result['questionChecks']=[dict(id=q['id'],status='supported',reason='원문과 적용 범위가 일치합니다.',evidence=['E1']) for q in request['questions']]
        if 'checks' in schema:
            result.update(checks=[dict(subject=k,status='conflict' if self.conflict and k=='scope' else 'supported',
                        reason='모의 범위 대조',evidence=['E1']) for k in ('claim','evidence','counterevidence','scope','application')])
        return dict(text=json.dumps(result),actual_model=self.model,stop_reason='end_turn',usage_complete=True,usage=dict(input_tokens=8,output_tokens=12))


def catalog(center,label,conditions):
    assert center==CENTER and conditions[0]['item']==ITEM
    cards=[dict(name='검증상품',sku=f'fixture/{i}',score=1-i/20,item=ITEM) for i in range(7)]
    return dict(products=cards[:5],productGroups=[dict(item=ITEM,count=len(cards),products=cards)],productStatus='matched',model='local-embedding-fixture',_groupRows={ITEM:cards})


@pytest.mark.parametrize('verdict,coverage,expected,label',[('CONFIRM',True,'CONFIRM','추천 상품'),
    ('CONFIRM',False,'HOLD','보류 이슈의 참고 상품'),('HOLD',True,'HOLD','보류 이슈의 참고 상품'),('REJECT',True,'REJECT','')])
def test_end_to_end_outcomes(tmp_path,verdict,coverage,expected,label):
    db,runs=tmp_path/'data.sqlite',tmp_path/'runs.sqlite'
    database(db,coverage)
    client=Client(verdict)
    result=start(PARAMS,db,runs,client,False,catalog)
    assert result['status']=='completed' and result['verdict']==expected
    assert result['center']==CENTER and result['dataset']=='panel' and result['resultKind']=='injected_test_client'
    assert result['questions'][-1]['role']=='verification'
    assert result['model']==client.model
    assert result['embeddingModel']==('local-embedding-fixture' if expected!='REJECT' else None)
    assert len(result['products'])==(0 if expected=='REJECT' else 5) and result['productLabel']==label
    count=client.calls
    assert count==2
    assert result['questionnaire']==[]
    assert sum(q['status']=='completed' for q in result['trace'])==6
    assert start(PARAMS,db,runs,client,False,catalog)['id']==result['id'] and client.calls==count
    assert history(runs)['runs'][0]['verdict']==expected
    if expected=='REJECT':
        with pytest.raises(ValueError): category_products(result['id'],ITEM,path=runs)
    else:
        page=category_products(result['id'],ITEM,5,2,runs)
        assert len(page['products'])==2 and page['count']==7


def test_conflict_or_wrong_issue_never_becomes_confirmed(tmp_path):
    db=tmp_path/'data.sqlite'
    database(db)
    failed=start(PARAMS,db,tmp_path/'fail',Client(wrong=True),False,catalog)
    assert failed['status']=='failed' and failed['verdict'] is None and not failed['products']
    held=start(PARAMS,db,tmp_path/'hold',Client(conflict=True),False,catalog)
    assert held['status']=='completed' and held['verdict']=='HOLD' and len(held['products'])==5
    assert held['questions'][-1]['role']=='verification'


def test_registered_sheer_concept_does_not_require_extra_fabric_description():
    center='detail.sheer_shell'
    old='outerwear.market_name.sheer_shell'
    definition={'replaces':old}
    assert concept_proof({old:'시어쉘'},center,definition)==(old,'시어쉘')
    assert concept_proof({'detail.see_through':'시스루'},center,definition)==(None,None)
    assert concept_proof({old:'시어쉘'},center,{})==(None,None)


def test_unregistered_person_never_calls_provider(tmp_path):
    db,runs=tmp_path/'data.sqlite',tmp_path/'runs'
    database(db)
    client=Client()
    with pytest.raises(ValueError): start({**PARAMS,'center':'expression:X'},db,runs,client,False,catalog)
    assert client.calls==0 and not runs.exists()


def test_global_rank_diversity_and_sheer_evidence():
    rows=[dict(sku=k,score=score,secondary=features) for k,score,features in [
        ('a',.92,['wool']),('b',.919,['wool']),('c',.915,['cord']),('d',.86,['other'])]]
    assert [r['sku'] for r in diverse(rows,'required')]==['a','c','b','d']
    assert not SHELL_PROOF.search('시어쉘 패딩') and SHELL_PROOF.search('반투명한 겉감')
    assert diverse([], 'required')==[]


def test_common_panel_replica_must_have_canonical_identity(tmp_path):
    path=tmp_path/'scope.sqlite'
    database(path)
    with sqlite3.connect(path) as db:
        db.row_factory=sqlite3.Row
        # A fixed-panel document has an observed original. An orphan panel record cannot enter the comparison.
        db.execute("""INSERT INTO monitor_documents SELECT 'observed/'||d.id,'observed',d.day,d.source,d.native_id,d.body
            FROM monitor_documents d WHERE d.cohort='panel' AND d.id NOT LIKE '%-7'""")
        db.execute("""INSERT INTO monitor_origins SELECT 'observed/'||o.doc,o.author,o.root,o.kind,NULL,NULL,'archive'
            FROM monitor_origins o WHERE o.doc NOT LIKE '%-7'""")
        db.execute("INSERT INTO monitor_reactions SELECT 'observed/'||doc,node,reaction,evidence FROM monitor_reactions")
        r=issues(db,{**PARAMS,'dataset':'all'})
        assert r['comparableScope']['periods'][0]['documents']==r['total']==7
        assert r['center']['comparableNow']==r['center']['now']==3 and r['center']['rankable']
        assert not r['comparable']


def test_refresh_cannot_leak_future_body_into_historical_analysis(tmp_path):
    path=tmp_path/'scope.sqlite'
    database(path)
    with sqlite3.connect(path) as db:
        db.row_factory=sqlite3.Row
        db.execute("INSERT INTO monitor_collection_memberships VALUES('7-0','fixture','2026-12-08T10:00:00+09:00')")
        r=issues(db,PARAMS)
        assert r['center']['now']==2 and r['total']==7
        assert '7-0' not in {q['document'] for q in r['evidence']}


def test_old_relation_stays_navigable_without_later_claims(tmp_path):
    path=tmp_path/'scope.sqlite'
    database(path)
    with sqlite3.connect(path) as db:
        db.row_factory=sqlite3.Row
        db.execute("INSERT INTO monitor_nodes VALUES('old','이전 특징','detail')")
        db.execute("INSERT INTO monitor_documents VALUES('old-doc','panel','2026-10-01','board','old-doc','살로몬 옷의 특징')")
        db.execute("INSERT INTO monitor_origins VALUES('old-doc','a1','original','post',NULL,NULL,'fixture')")
        db.execute("INSERT INTO monitor_claims VALUES('old-doc','c',?,'old','old-g',?,'has_feature',0,7)",(CENTER,ITEM))
        db.execute("INSERT INTO monitor_reactions VALUES('old-doc','old','mention','[[\"mention\",0,1]]')")
        r=issues(db,PARAMS)
        old=next(e for e in r['relations'] if e['other']=='old')
        assert (old['history'],old['now'],old['previous'])==(1,0,0)
        focused=issues(db,{**PARAMS,'center':'old'})
        assert focused['center']['id']=='old' and focused['center']['now']==0


def test_two_leg_brand_detail_requires_same_garment_and_counts_one_document(tmp_path):
    path=tmp_path/'graph.sqlite'
    database(path)
    with sqlite3.connect(path) as db:
        db.row_factory=sqlite3.Row
        db.execute("INSERT INTO monitor_nodes VALUES('detail.sheer_shell','시어쉘 겉감','detail')")
        for d,garment in [('7-0','g'),('7-1','different')]:
            db.execute("INSERT INTO monitor_reactions VALUES(?,'detail.sheer_shell','mention','[[\"mention\",0,1]]')",(d,))
            for claim in ('feature1','feature2'):
                db.execute("INSERT INTO monitor_claims VALUES(?,?,?,'detail.sheer_shell',?,?,'has_feature',0,6)",(d,claim,ITEM,garment,ITEM))
        for center,other in [(CENTER,'detail.sheer_shell'),('detail.sheer_shell',CENTER)]:
            scoped=issues(db,{**PARAMS,'center':center})
            edge=next(e for e in scoped['relations'] if e['other']==other)
            assert edge['now']==1 and edge['history']==1 and edge['item']==ITEM
            assert edge['relationType']=='garment_brand_feature' and edge['evidence']['path']==[center,ITEM,other]
            assert len(set(edge['evidence']['claims']))==2


def test_registered_future_chronological_profile_requires_equal_maturity(tmp_path):
    path=tmp_path/'profiles.sqlite'
    database(path)
    with sqlite3.connect(path) as db:
        db.row_factory=sqlite3.Row
        prepare_tables(db)
        days=['2026-12-03','2026-12-05','2026-12-06','2026-12-07']
        rows=[]
        for day in days:
            key=day+'-root'
            native='observed/board/'+key
            db.execute('INSERT INTO monitor_documents VALUES(?,?,?,?,?,?)',(native,'observed',day,'board',key,'살로몬 패딩'))
            db.execute('INSERT INTO monitor_origins VALUES(?,?,?,?,?,?,?)',(native,'author',key,'post',None,None,'new'))
            db.execute('INSERT INTO monitor_reactions VALUES(?,?,?,?)',(native,CENTER,'mention','[["mention",0,3]]'))
            rows.append(dict(source='board',record_id=key,root_id=key,record_type='post',published_at=day+'T02:00:00+09:00'))
        scope=dict(approved=True,comparisonEligible=True,samplingMode='chronological',source='board',url='fixture-board',
                   selection='first post',timezone='Asia/Seoul',commentScope='public',commentWindowHours=6,rootsPerDay=1)
        for day in days:
            # Nightly collector has a fully matured six-hour window and records yesterday's selection as complete.
            hour='2026-12-08T11:00:00+09:00'
            register(db,'new',dict(scope=scope,collectedAt=hour,documents=rows,
                 days=[dict(day=day,complete=True,commentsComplete=True,partialDay=False)]))
        assert db.execute('SELECT sum(complete) FROM monitor_profile_days').fetchone()[0]==4
        # Backdating to December 7 cannot reveal the completed December 8 capture.
        scoped=issues(db,{**PARAMS,'dataset':'all'})
        assert not scoped['comparableScope']
        register(db,'new',dict(scope=scope,collectedAt=hour,documents=rows,
                 days=[dict(day='2026-12-08',complete=False,commentsComplete=False,partialDay=True)]))
        future=issues(db,dict(center=CENTER,dataset='all',start='2026-12-07',end='2026-12-08'))
        assert future['comparableScope']['groups'][0]['panel'].startswith('collection:board:')
        assert [p['documents'] for p in future['comparableScope']['periods']]==[1,1,1]
