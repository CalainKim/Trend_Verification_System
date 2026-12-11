import sqlite3
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from monitor_api import issues
from monitor_index import SCHEMA, garment_mention

def setup_db(comparable):
    db=sqlite3.connect(':memory:')
    db.row_factory=sqlite3.Row
    db.executescript(SCHEMA)
    db.execute("INSERT INTO monitor_meta VALUES(1,'test','{}')")
    db.executemany('INSERT INTO monitor_nodes VALUES (?,?,?)',
                   [('person','인물','person'),('coat','코트','item')]+[(k,k,'detail') for k in ['a','b','c','d']])
    for day,counts in [('2026-12-06',[10,1,0,3]),('2026-12-07',[16,3,1,2])]:
        db.execute('INSERT INTO monitor_coverage VALUES(?,?,?)',('panel',day,int(comparable)))
        for i in range(max(counts)):
            did=day+'/'+str(i)
            db.execute('INSERT INTO monitor_documents VALUES(?,?,?,?,?,?)',(did,'panel',day,'board',did,'인물의 코트'))
            db.execute('INSERT INTO monitor_origins VALUES(?,?,?,?,?,?,?)',(did,'author',did,'post',None,None,'trial'))
            db.execute('INSERT INTO monitor_reactions VALUES(?,?,?,?)',(did,'person','mention','[["mention",0,2]]'))
            for key,count in zip('abcd',counts):
                if i<count:
                    for repeat in ('1','2'):
                        db.execute('INSERT INTO monitor_claims VALUES(?,?,?,?,?,?,?,?,?)',
                                   (did,key+repeat,'person',key,repeat,'coat','person_feature',0,5))
        db.execute('INSERT INTO monitor_daily_reactions VALUES(?,?,?,?,?,?,?)',('panel',day,'person','mention',max(counts),max(counts),100))
    return db

def test_relation_deltas_deduplicate_documents_and_distinguish_zero():
    db=setup_db(True)
    try:
        r=issues(db,dict(dataset='panel',start='2026-12-07',end='2026-12-07',center='person'))
        assert [(e['other'],e['previous'],e['now'],e['percent']) for e in r['relations']]==[
            ('a',10,16,60),('b',1,3,200),('c',0,1,None),('d',3,2,-33.3)]
        assert r['relations'][2]['status']=='직전 없음'
        assert sum(x['count'] for x in r['reactions'])==r['center']['now']==16
    finally: db.close()

def test_different_sampling_scopes_do_not_produce_percentages():
    db=setup_db(False)
    try:
        r=issues(db,dict(dataset='panel',start='2026-12-07',end='2026-12-07',center='person'))
        assert not r['comparable']
        assert r['coverageReason']
        assert all(x['status']=='관찰' and x['percent'] is None for x in r['relations'])
    finally: db.close()

def test_single_document_is_visible_without_turning_repeated_claims_into_issue_signals():
    db=setup_db(True)
    try:
        params=dict(dataset='panel',start='2026-12-07',end='2026-12-07')
        db.execute("DELETE FROM monitor_documents WHERE day=? AND id<>?",('2026-12-07','2026-12-07/0'))
        overview=issues(db,params)
        assert overview['center']['id']=='person'
        assert [(n['id'],n['now']) for n in overview['candidates']]==[('person',1)]
        selected=issues(db,dict(params,center='person'))
        assert selected['center']['now']==selected['evidenceTotal']==1
        assert len(selected['relations'])==4
        assert all(r['now']==1 and not r['issueCandidate'] for r in selected['relations'])
    finally: db.close()

def test_body_type_and_kinship_do_not_name_garment_attributes():
    assert not garment_mention('trousers.leg_shape.straight','스트레이트 체형',0,5)
    assert garment_mention('trousers.leg_shape.straight','스트레이트 팬츠',0,5)
    assert not garment_mention('material.wool','울 엄마',0,1)
    assert garment_mention('material.wool','울 코트',0,1)
