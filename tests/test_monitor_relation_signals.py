import sqlite3
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from monitor_api import issues
from monitor_index import SCHEMA

CENTER='person:fixture'
FEATURE='detail.sheer_shell'
COAT='outerwear.coat'
OTHER='textile.velvet'
DAYS=['2026-12-05','2026-12-06','2026-12-07']
PARAMS=dict(dataset='panel',start=DAYS[2],end=DAYS[2],center=CENTER)


def fixture(patterns,one_root=False,replica=False):
    db=sqlite3.connect(':memory:')
    db.row_factory=sqlite3.Row
    db.executescript(SCHEMA)
    db.execute("INSERT INTO monitor_meta VALUES(1,'fixture','{}')")
    db.executemany('INSERT INTO monitor_nodes VALUES(?,?,?)',[(CENTER,'착용 인물','person'),(FEATURE,'시어쉘 겉감','detail'),
                    (COAT,'코트','item'),(OTHER,'벨벳','textile')])
    for day,opinions in zip(DAYS,patterns):
        db.execute("INSERT INTO monitor_coverage VALUES('panel',?,1)",(day,))
        for cohort in (('observed','panel') if replica else ('panel',)):
            for i in range(30):
                native=f'{day}-{i}'
                doc=f'{cohort}/{native}'
                root='same-thread' if one_root else native
                body='시어쉘 겉감은 예뻐요. 이 옷의 겉감은 불편해요. 또 다른 옷도 봤어요.'
                db.execute('INSERT INTO monitor_documents VALUES(?,?,?,?,?,?)',(doc,cohort,day,'fashion',native,body))
                db.execute('INSERT INTO monitor_origins VALUES(?,?,?,?,?,?,?)',(doc,f'A{i}',root,'post',None,None,'dataset'))
                # This neighbor is individually stable in all three periods.
                db.execute('INSERT INTO monitor_reactions VALUES(?,?,?,?)',(doc,FEATURE,'mention','[["mention",0,3]]'))
                if i>=len(opinions): continue
                db.execute('INSERT INTO monitor_reactions VALUES(?,?,?,?)',(doc,CENTER,'mention','[["mention",0,3]]'))
                garment=doc+'/coat'
                facts=[('wear',CENTER,COAT,'wears',garment),('detail',COAT,FEATURE,'has_feature',garment),
                       ('summary',CENTER,FEATURE,'person_feature',garment),('duplicate',CENTER,FEATURE,'person_feature',garment)]
                action=opinions[i]
                target=OTHER if action=='other' else FEATURE
                bound=doc+'/second' if action=='foreign' else garment
                if action in ('other','foreign'):
                    facts.append(('additional',COAT,target,'has_feature',bound))
                for key,left,right,relation,g in facts:
                    db.execute('INSERT INTO monitor_claims VALUES(?,?,?,?,?,?,?,?,?)',(doc,key,left,right,g,COAT,relation,0,6))
                polls=['positive','negative'] if action=='mixed' else ['negative'] if action in ('foreign','other') else [action]
                for vote in polls:
                    if vote=='mention': continue
                    a,b=(0,11) if vote=='positive' else (13,28)
                    db.execute('INSERT INTO monitor_reaction_details VALUES(?,?,?,?,?,?,?,?,?)',
                               (doc,target,target,'direct',vote,a,b,'review',bound))
    return db


def relation(result,other,kind='person_feature'):
    return next(x for x in result['relations'] if x['other']==other and x['relationType']==kind)


def counts(edge):
    return {r['id']:r['count'] for r in edge['reactions']}


def test_longer_query_keeps_relations_when_comparison_becomes_unavailable():
    db=fixture([['mention']*3,['mention']*4,['mention']*10])
    try:
        short=issues(db,PARAMS)
        assert short['relationComparison']['eligible']
        assert relation(short,FEATURE)['issueCandidate']
        long=issues(db,{**PARAMS,'start':DAYS[1]})
        assert not long['relationComparison']['eligible']
        edge=relation(long,FEATURE)
        assert edge['now']==14 and not edge['issueCandidate']
        assert edge['comparison']['mode']=='unavailable'
        assert long['relationComparison']['reason']
        assert len(long['relationComparison']['periods'])==3
    finally:db.close()


def test_negative_evaluations_can_be_the_issue_while_volume_and_neighbor_stay_flat():
    prior=['mention']*10
    db=fixture([prior,prior,['negative']*6+['mention']*4],replica=True)
    try:
        result=issues(db,{**PARAMS,'dataset':'all'})
        edge=relation(result,FEATURE)
        assert result['comparable'] is False and edge['comparison']['mode']=='common_panel'
        assert not next(n for n in result['candidates'] if n['id']==FEATURE)['rankable']
        assert edge['issueCandidate'] and edge['signals']==['negative'] and edge['reactionTone']=='negative'
        periods=edge['comparison']['periods']
        assert [p['documents'] for p in periods]==[10,10,10] and [p['negative'] for p in periods]==[6,0,0]
        assert counts(edge)['negative']==6 and counts(edge)['mention']==4
        reverse=relation(issues(db,{**PARAMS,'dataset':'all','center':FEATURE}),CENTER)
        assert reverse['reactionTone']==edge['reactionTone'] and counts(reverse)==counts(edge)
    finally: db.close()


def test_garment_target_dedup_and_direction_evidence():
    db=fixture([['mention']*2,['mention']*3,['mixed','foreign','other','review','mention']])
    try:
        result=issues(db,PARAMS)
        feature=relation(result,FEATURE)
        assert feature['issueCandidate'] and feature['signals']==['attention']
        assert counts(feature)==dict(positive=0,negative=0,mixed=1,unknown=1,mention=3)
        assert feature['reactionTone']=='neutral' and feature['now']==5
        assert {r['polarity'] for r in feature['reactionEvidence']}=={'positive','negative','unknown'}
        assert all(r['target']==FEATURE and r['garment'].endswith('/coat') and r['hit'] for r in feature['reactionEvidence'])
        outfit=relation(result,COAT,'wears')
        assert counts(outfit)['negative']==1 and counts(outfit)['mixed']==1
        assert result['reactions'][0]['count']==0 and result['reactions'][1]['count']==0
    finally: db.close()


def test_single_thread_spike_and_single_document_never_imply_a_repeated_issue():
    for latest in [['negative']*9,['positive']]:
        db=fixture([['mention'],['mention'],latest],one_root=True)
        try:
            edge=relation(issues(db,PARAMS),FEATURE)
            assert not edge['issueCandidate'] and edge['reactionTone']=='neutral'
            assert edge['comparison']['periods'][0]['largestRootShare']==1
            assert edge['now']==len(latest)
        finally: db.close()


def test_strong_opinion_direction_can_be_shown_among_many_simple_mentions():
    db=fixture([['mention']*8,['mention']*10,['positive']*5+['mention']*15])
    try:
        edge=relation(issues(db,PARAMS),FEATURE)
        assert edge['reactionTone']=='positive' and counts(edge)['mention']==15
        assert '5건' in edge['toneReason']
    finally: db.close()
