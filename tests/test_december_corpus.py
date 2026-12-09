"""No network or external model calls; exercise origin neutrality and archive lineage."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
TEAM=ROOT
sys.path[:0]=[str(ROOT/'scripts'),str(TEAM/'scripts'),str(TEAM/'src'),str(TEAM/'scripts/reaction_demo')]
from monitor_index import SCHEMA,index_document
from monitor_api import issues
from monitor_synthetic_voice import SyntheticVoice
from theme_corpus.expand_20261208 import BASE,DEST,CUTOFF,DESIGNS,SEEDS,generate,news,SOURCE_FILE
from evidence_graph.reader import read

class DecemberTests(unittest.TestCase):
    def test_deterministic_scenarios_and_cutoff(self):
        rows=generate()
        self.assertEqual(rows,generate())
        self.assertEqual(len(rows),sum(v[0] for v in DESIGNS.values()))
        ids={r['record_id']:r for r in rows}
        self.assertEqual(len(ids),len(rows))
        self.assertTrue(all(r['published_at']<=CUTOFF for r in rows))
        for r in rows:
            root=ids[r['origin_id']]
            self.assertLessEqual(root['published_at'],r['published_at'])
            self.assertEqual(root['source'],r['source'])
        self.assertEqual(sum(r['audit']['scenario']=='single_expression' for r in rows),1)
        self.assertTrue(all('verdict' not in r and 'hits' not in r for r in rows))

    def test_registered_short_news_and_distinct_event_date(self):
        registry=json.loads(SOURCE_FILE.read_text(encoding='utf8'))
        rows=news(registry)
        self.assertEqual(len(rows),6)
        self.assertTrue(all(len(r['text'].split())<=25 and r['record_type']=='article_excerpt' for r in rows))
        late=next(r for r in rows if r['record_id']=='fashionn:63421')
        self.assertEqual(late['day'],'2026-12-08')
        self.assertEqual(late['event_day'],'2026-11-26')
        registry['documents'][0]['source']='unregistered'
        with self.assertRaises(KeyError): news(registry)

    def test_same_sentence_has_same_reading_for_all_origins(self):
        db=sqlite3.connect(':memory:');db.executescript(SCHEMA)
        signatures=[]
        for cohort,kind in [('observed','article_excerpt'),('synthetic','post'),('expanded','comment')]:
            row=dict(record_id='one',source='registered-fashion',day='2026-12-08',record_type=kind,
                     text='주우재가 입은 살로몬 패딩은 은은하게 비치는 시어쉘 겉감이 좋아요.')
            index_document(db,row,cohort,SEEDS)
            index_document(db,row,cohort,SEEDS)
            did=cohort+'/registered-fashion/one'
            signatures.append((db.execute('SELECT node,reaction FROM monitor_reactions WHERE doc=? ORDER BY node',(did,)).fetchall(),
                               db.execute('SELECT left_id,right_id,relation FROM monitor_claims WHERE doc=? ORDER BY left_id,right_id',(did,)).fetchall()))
        self.assertEqual(signatures[0],signatures[1]);self.assertEqual(signatures[1],signatures[2])
        self.assertEqual(db.execute('SELECT count(*) FROM monitor_documents').fetchone()[0],3)
        db.close()

    def test_detail_is_not_inferred_from_product_name(self):
        r=read(dict(id='name',text='시어쉘 패딩이라는 상품명을 봤어요. 겉감이 비치는지는 설명에 없었어요.'),SEEDS)
        self.assertNotIn('detail.sheer_shell',{n['id'] for n in r['nodes']})
        r=read(dict(id='detail',text='주우재가 입은 살로몬 패딩은 은은하게 비치는 시어쉘 겉감이에요.'),SEEDS)
        edges={(c['source'],c['target']) for c in r['claims'] if c['status']=='supported'}
        self.assertIn(('expression:주우재','detail.sheer_shell'),edges)
        self.assertIn(('outerwear.puffer','brand:살로몬'),edges)
        r=read(dict(id='reply',text='코트 안에 헨리넥 셔츠를 이너로 입어보세요.'),SEEDS)
        self.assertTrue(any(c['source']=='tops.shirt' and c['target']=='tops.neck.henley' for c in r['claims']))
        self.assertFalse(any(c['source']=='outerwear.coat' and c['target']=='tops.neck.henley' for c in r['claims']))

    def test_synthetic_voice_preserves_observed_text_and_reaction_highlights(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        text = '출근 전에 입어봤어요. 주우재가 입은 살로몬 패딩은 은은하게 비치는 시어쉘 겉감이 좋아요.'
        row = dict(record_id='voice', source='dec-fashion-look', day='2026-12-08', text=text)
        voice = SyntheticVoice([text])
        index_document(db, dict(row, provenance='observed'), 'observed', SEEDS, voice=voice)
        index_document(db, dict(row, provenance='synthetic'), 'expanded', SEEDS, voice=voice)
        bodies = dict(db.execute('SELECT cohort,body FROM monitor_documents'))
        self.assertEqual(bodies['observed'], text)
        self.assertNotEqual(bodies['expanded'], text)
        self.assertIn('살로몬 패딩', bodies['expanded'])
        self.assertIn('시어쉘 겉감', bodies['expanded'])
        for cohort, body in bodies.items():
            did = cohort + '/dec-fashion-look/voice'
            reading, = db.execute("SELECT evidence FROM monitor_reactions WHERE doc=? AND node='detail.sheer_shell'", (did,)).fetchone()
            direction, start, end = json.loads(reading)[0]
            self.assertEqual(direction, 'positive')
            self.assertIn('좋', body[start:end])
            claims = db.execute("SELECT start,end FROM monitor_claims WHERE doc=? AND right_id='detail.sheer_shell'", (did,)).fetchall()
            self.assertTrue(claims)
            self.assertTrue(all('시어쉘' in body[start:end] for start,end in claims))

    def test_unified_query_counts_each_origin_once_excludes_panel_replica(self):
        db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row;db.executescript(SCHEMA)
        db.execute("INSERT INTO monitor_meta VALUES(1,'fixture','{}')")
        for i,cohort in enumerate(('observed','synthetic','theme','expanded','panel')):
            row=dict(record_id=str(i),source='fashion',day='2026-12-08',text='살로몬 패딩을 봤어요.')
            index_document(db,row,cohort,SEEDS)
        db.execute("INSERT INTO monitor_daily_reactions SELECT d.cohort,d.day,r.node,r.reaction,count(*),count(*),100 FROM monitor_documents d JOIN monitor_reactions r ON r.doc=d.id GROUP BY d.cohort,d.day,r.node,r.reaction")
        r=issues(db,dict(center='brand:살로몬',start='2026-12-08',end='2026-12-08'))
        self.assertEqual(r['dataset'],'all');self.assertEqual(r['total'],4);self.assertEqual(r['center']['now'],4)
        self.assertEqual(sum(x['count'] for x in r['reactions']),4)
        db.close()

    def test_supported_attribute_feedback_and_ambiguous_spelling(self):
        db=sqlite3.connect(':memory:');db.executescript(SCHEMA)
        for ident,text,feature,expected in [
            ('velvet','코스 코트의 벨벳 소재는 윤기가 은은해서 좋아요.','textile.velvet','positive'),
            ('hood','코스 패딩의 탈부착 후드는 무거워서 불편해요.','outerwear.detail.detachable_hood','negative'),
            ('single','요즘은 에이투 디자인이 예쁜 듯.','expression:에이투','positive')]:
            index_document(db,dict(record_id=ident,source='fashion',day='2026-12-08',text=text),'observed',SEEDS)
            row=db.execute('SELECT reaction FROM monitor_reactions WHERE doc=? AND node=?',('observed/fashion/'+ident,feature)).fetchone()
            self.assertEqual(row,(expected,))
        r=read(dict(id='coat',text='코스 코트의 하이넥 디자인은 목을 덮어요.'),SEEDS)
        self.assertIn('outerwear.collar.high',{n['id'] for n in r['nodes']})
        r=read(dict(id='unclear',text='코트와 셔츠의 하이넥을 비교했어요.'),SEEDS)
        self.assertFalse(any(c['target']=='outerwear.collar.high' for c in r['claims']))
        db.close()

    def test_frozen_base_bytes_preserved_in_expanded_edition(self):
        original=hashlib.sha256();combined=hashlib.sha256();count=0
        with (BASE/'records.jsonl').open('rb') as base,(DEST/'records.jsonl').open('rb') as expanded:
            for line in base:
                self.assertEqual(line,expanded.readline());original.update(line);combined.update(line);count+=1
            self.assertEqual(count,150000)
            for line in expanded: combined.update(line);count+=1
        old=json.loads((BASE/'manifest.json').read_text(encoding='utf8'))
        new=json.loads((DEST/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(original.hexdigest(),old['sha256'])
        self.assertEqual(combined.hexdigest(),new['sha256']);self.assertEqual(count,new['total'])
        with sqlite3.connect(DEST/'records.sqlite3') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM records').fetchone()[0],count)

if __name__=='__main__': unittest.main()
