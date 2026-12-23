"""Reaction attribution regressions; no network, model inference or production writes."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
TEAM=ROOT
sys.path[:0]=[str(ROOT/'scripts'),str(TEAM/'scripts'),str(TEAM/'src'),str(TEAM/'scripts/reaction_demo')]
from monitor_index import SCHEMA,index_document
from monitor_readings import ReadOnlyModelCache
from theme_corpus.expand_20261208 import SEEDS

SHEER='detail.sheer_shell'
SALOMON='brand:살로몬'
PERSON='expression:주우재'
OUTFIT='주우재가 입은 살로몬 패딩은 은은하게 비치는 시어쉘 겉감이에요. '


class ReactionTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.executescript(SCHEMA)
        self.counter=0

    def tearDown(self):
        self.db.close()

    def index(self,text,**kwargs):
        self.counter+=1
        row=dict(source='fashion',record_id=str(self.counter),day='2026-12-08',text=text)
        index_document(self.db,row,'observed',SEEDS,**kwargs)
        return 'observed/fashion/'+row['record_id']

    def reaction(self,did,node):
        return self.db.execute('SELECT reaction FROM monitor_reactions WHERE doc=? AND node=?',(did,node)).fetchone()[0]

    def test_missed_predicates_and_transparency_references(self):
        for phrase,expected in [('시어쉘 겉감이 예뻐요.','positive'),('시어쉘 겉감이 조금 아쉬워요.','negative'),
                                ('안쪽이 보여서 저는 불편해요.','negative'),('충전재가 비치는 모습이 좋아요.','positive')]:
            with self.subTest(phrase=phrase):
                did=self.index(OUTFIT+phrase)
                self.assertEqual(self.reaction(did,SHEER),expected)
                self.assertEqual(self.reaction(did,SALOMON),expected)
                self.assertEqual(self.reaction(did,PERSON),'mention')
                details=self.db.execute('SELECT target,scope,polarity,start,end FROM monitor_reaction_details WHERE doc=? AND node=?',(did,SALOMON)).fetchall()
                self.assertTrue(details)
                for target,scope,polarity,start,end in details:
                    self.assertEqual((target,scope,polarity),(SHEER,'garment_related',expected))
                    self.assertIn((OUTFIT+phrase)[start:end].strip(),phrase)

    def test_factual_transparency_and_other_reason_stay_mentions(self):
        for phrase in ['', '빛에 따라 비치는 정도를 살펴봤어요.',
                       '비치는 겉감 때문이 아니라 짧은 기장이 마음에 들어요.']:
            did=self.index(OUTFIT+phrase)
            self.assertEqual(self.reaction(did,SHEER),'mention')
            self.assertEqual(self.reaction(did,PERSON),'mention')

    def test_brand_direct_vs_product_price_retains_target(self):
        direct=self.index('살로몬은 별로예요.')
        product=self.index('살로몬 패딩은 너무 비싸요.')
        self.assertEqual(self.reaction(direct,SALOMON),'negative')
        self.assertEqual(self.reaction(product,SALOMON),'negative')
        self.assertEqual(self.db.execute('SELECT target,scope FROM monitor_reaction_details WHERE doc=? AND node=?',(direct,SALOMON)).fetchall(),[(SALOMON,'direct')])
        self.assertEqual(self.db.execute('SELECT target,scope FROM monitor_reaction_details WHERE doc=? AND node=?',(product,SALOMON)).fetchall(),[('outerwear.puffer','garment_related')])

    def test_mixed_negation_questions_and_sarcasm(self):
        for text,expected in [('시어쉘 겉감은 예쁘지만 비치는 건 부담스러워요.','mixed'),
                              ('시어쉘 겉감이 예쁘지 않아요.','negative'),
                              ('시어쉘 겉감이 싫지 않아요.','mention'),
                              ('시어쉘 겉감은 별로인가요?','mention'),
                              ('시어쉘 겉감이 참 좋네요. 속이 다 보이니 돈 아깝다.','unknown')]:
            with self.subTest(text=text):
                did=self.index(text)
                self.assertEqual(self.reaction(did,SHEER),expected)
                if expected=='unknown':
                    self.assertEqual(self.db.execute('SELECT status FROM monitor_reading_states WHERE doc=?',(did,)).fetchone()[0],'review_required')

    def test_two_garments_do_not_share_brand_reactions(self):
        did=self.index('살로몬 패딩은 은은하게 비치는 시어쉘 겉감이 예뻐요. 코스 셔츠의 코듀로이 소재는 잔잔한 골이 불편해요.')
        self.assertEqual(self.reaction(did,SALOMON),'positive')
        self.assertEqual(self.reaction(did,'brand:코스'),'negative')
        targets=self.db.execute('SELECT DISTINCT target FROM monitor_reaction_details WHERE doc=? AND node=?',(did,SALOMON)).fetchall()
        self.assertEqual(targets,[(SHEER,)])

    def test_ambiguous_reference_is_review_not_inherited(self):
        did=self.index('살로몬 패딩과 코스 패딩은 은은하게 비치는 시어쉘 겉감이에요. 안쪽이 보여서 불편해요.')
        self.assertEqual(self.reaction(did,SALOMON),'mention')
        self.assertEqual(self.reaction(did,'brand:코스'),'mention')
        self.assertEqual(self.reaction(did,SHEER),'mention')
        self.assertEqual(self.db.execute('SELECT status FROM monitor_reading_states WHERE doc=?',(did,)).fetchone()[0],'review_required')

    def test_document_is_counted_once_despite_several_evaluations(self):
        row=dict(source='fashion',record_id='duplicate',day='2026-12-08',text=OUTFIT+'시어쉘 겉감이 예뻐요. 시어쉘 겉감이 조금 아쉬워요.')
        for _ in range(2): index_document(self.db,row,'observed',SEEDS)
        did='observed/fashion/duplicate'
        self.assertEqual(self.reaction(did,SALOMON),'mixed')
        self.assertEqual(self.db.execute('SELECT count(*) FROM monitor_reactions WHERE doc=? AND node=?',(did,SALOMON)).fetchone()[0],1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM monitor_documents').fetchone()[0],1)

    def test_fallback_status_does_not_claim_model_execution(self):
        did=self.index(OUTFIT)
        method,status,note=self.db.execute('SELECT method,status,note FROM monitor_reading_states WHERE doc=?',(did,)).fetchone()
        self.assertEqual((method,status),('rules','complete'))
        self.assertIn('신규 실행 없음',note)

    def test_collected_discussion_is_not_manufactured_product_dislike(self):
        # Real captured mf excerpts: questions, a comparison, and a reply with
        # only its parent topic available. No claim that they are direct dislikes.
        for text in [
            '살로몬 패딩 솜뭉침 극소수만 해당하는건가?\nㅇㅈㄹ나는 옷을 사람들이 조용히 입고 있을리가 없는데... 팔린게 몇갠데 뭉친다는 케이스가 별로 없네',
            'ㅈ신사 블프때 랭킹 높앗던 패딩 처음 봣는데\n시발 충격이노\n이번에 욕 쳐먹는 살로몬 시스루 패딩 그 이상임',
            '살로몬 패딩 논란난거 오리지날 아니었노\n중국 브랜드 라이센스 받아와서 중국보다 더 못 만드는게 한국 산업의 현 주소인거임..?']:
            did=self.index(text)
            self.assertEqual(self.reaction(did,SALOMON),'mention')
            self.assertFalse(self.db.execute('SELECT 1 FROM monitor_reactions WHERE doc=? AND node=?',(did,SHEER)).fetchone())
        row=dict(source='fashion',record_id='reply',day='2026-12-08',text='확인하고 아 나만그런거 아니구나 안심하고 지나감',parent_context=OUTFIT)
        index_document(self.db,row,'observed',SEEDS)
        self.assertFalse(self.db.execute("SELECT 1 FROM monitor_reactions WHERE doc='observed/fashion/reply' AND node IN (?,?)",(SHEER,SALOMON)).fetchone())

    def test_explicit_product_complaint_without_named_sheer_attribute(self):
        for phrase in ['살로몬 패딩은 충전재가 뭉쳐서 불편해요.',
                       '살로몬 패딩은 솜뭉침이 너무 심해요.',
                       '살로몬 패딩은 안쪽이 다 비쳐서 부담스러워요.']:
            did=self.index(phrase)
            self.assertEqual(self.reaction(did,SALOMON),'negative')
            self.assertEqual(self.db.execute('SELECT DISTINCT target FROM monitor_reaction_details WHERE doc=? AND node=?',(did,SALOMON)).fetchall(),[('outerwear.puffer',)])
            self.assertFalse(self.db.execute('SELECT 1 FROM monitor_reactions WHERE doc=? AND node=?',(did,SHEER)).fetchone())

    def test_new_snapshot_refreshes_original_once_preserves_collection_memberships(self):
        row=dict(source='fashion',record_id='snapshot',day='2026-12-08',text='살로몬 패딩은 좋아요.')
        did='observed/fashion/snapshot'
        self.db.executemany('INSERT INTO monitor_batches VALUES (?,?,?,?)',[
            ('time-sample','chronological',1,'2026-12-08T10:00:00+09:00'),
            ('search-sample','exploration',0,'2026-12-08T11:00:00+09:00')])
        index_document(self.db,row,'observed',SEEDS,batch='time-sample',collected_at='2026-12-08T10:00:00+09:00')
        index_document(self.db,dict(row,text='살로몬 패딩은 불편해요.',last_checked_at='2026-12-08T11:00:00+09:00'),
                       'observed',SEEDS,batch='search-sample',collected_at='2026-12-08T11:00:00+09:00')
        # Replaying an older snapshot cannot restore stale text or polarity.
        index_document(self.db,row,'observed',SEEDS,batch='time-sample',collected_at='2026-12-08T09:00:00+09:00')
        self.assertEqual(self.reaction(did,SALOMON),'negative')
        self.assertEqual(self.db.execute('SELECT count(*) FROM monitor_documents').fetchone()[0],1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM monitor_reactions WHERE node=?',(SALOMON,)).fetchone()[0],1)
        self.assertEqual(self.db.execute('SELECT batch FROM monitor_origins WHERE doc=?',(did,)).fetchone()[0],'search-sample')
        self.assertEqual(self.db.execute('SELECT count(*) FROM monitor_collection_memberships WHERE doc=?',(did,)).fetchone()[0],2)
        self.assertEqual(self.db.execute('SELECT max(b.comparison_eligible) FROM monitor_collection_memberships m JOIN monitor_batches b ON b.batch=m.batch WHERE m.doc=?',(did,)).fetchone()[0],1)


class CacheTests(unittest.TestCase):
    def test_readonly_cache_requires_identity_and_offsets(self):
        # Build a small compatible cache without calling queue/worker/model APIs.
        from discovery import model_bridge
        row=dict(id='cache-test',provenance='observed',source='fashion',record_id='cached',day='2026-12-08',
                 text='살로몬 셔츠의 코듀로이 소재가 좋아요.')
        current=model_bridge.original(row)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'readings.sqlite3'
            model=model_bridge.reader('fast',path)
            targets=model.candidates(current)
            self.assertTrue(targets)
            result=dict(models=model.MODELS,spans=[],decisions=[dict(h,sentiment='positive',linked=True) for h in targets])
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE readings (key TEXT,version TEXT,source TEXT,record_id TEXT,status TEXT,input_json TEXT,result_json TEXT,updated_at TEXT)')
                db.execute('INSERT INTO readings VALUES(?,?,?,?,?,?,?,?)',(model.identity(current),model.VERSION,row['source'],row['record_id'],'complete',json.dumps(current),json.dumps(result),'2026-12-08'))
                db.commit()
            before=path.read_bytes()
            with closing(ReadOnlyModelCache(path)) as cache:
                saved=cache.lookup(row)
                self.assertEqual(saved['mode'],'fast')
                self.assertIsNone(cache.lookup(dict(row,text=row['text']+' 새 문장.')))
                self.assertIsNone(cache.lookup(dict(row,parent_context='다른 원글')))
                # Origin class does not change the interpretation of identical text.
                self.assertIsNotNone(cache.lookup(dict(row,provenance='synthetic')))
                with closing(sqlite3.connect(':memory:')) as monitor:
                    monitor.executescript(SCHEMA)
                    index_document(monitor,row,'observed',SEEDS,readings_cache=cache)
                    self.assertEqual(monitor.execute('SELECT method FROM monitor_reading_states').fetchone()[0],'cache+rules')
                    self.assertEqual(monitor.execute("SELECT DISTINCT reader FROM monitor_reaction_details WHERE target='textile.corduroy'").fetchall(),[('model_cache_fast',)])
                    self.assertIn('Kanana 미실행',monitor.execute('SELECT note FROM monitor_reading_states').fetchone()[0])
            self.assertEqual(before,path.read_bytes())
            result['decisions'][0]['start']+=1
            with closing(sqlite3.connect(path)) as db:
                db.execute('UPDATE readings SET result_json=?',(json.dumps(result),));db.commit()
            with closing(ReadOnlyModelCache(path)) as cache:
                self.assertIsNone(cache.lookup(row))


if __name__=='__main__': unittest.main()
