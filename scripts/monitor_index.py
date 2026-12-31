"""Index approved originals and synthetic trials alongside the monitor's commerce tables."""
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
from pathlib import Path
import sqlite3
import sys
from monitor_readings import (VERSION as READING_VERSION, ReadOnlyModelCache,
    SENTENCES, garment_for, literal_readings, project_readings)
from monitor_synthetic_voice import SyntheticVoice
from monitor_node_context import MOCKNECK_PILOT, load_json

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / 'data/signals.sqlite'
TEAM = ROOT
DATASETS = {'all':'통합 자료', 'expanded':'12월 확장 자료', 'panel': '실제 · 더쿠 패션 고정 표본', 'menswear':'실제 · 남자패션 고정 표본', 'observed': '실제 · 보관본과 추가 수집',
            'synthetic': '15만 건 보관본 / 전체 합성', 'theme': '추가 5만 건 / 합성 테마'}
SCHEMA = """
CREATE TABLE IF NOT EXISTS monitor_documents (
 id TEXT PRIMARY KEY, cohort TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL,
 native_id TEXT NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS monitor_documents_period ON monitor_documents(cohort,day);
CREATE TABLE IF NOT EXISTS monitor_origins(doc TEXT PRIMARY KEY, author TEXT, root TEXT, kind TEXT,
 url TEXT, collected_at TEXT, batch TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_batches (
 batch TEXT PRIMARY KEY, sampling_mode TEXT NOT NULL, comparison_eligible INTEGER NOT NULL, collected_at TEXT
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_collection_memberships (
 doc TEXT NOT NULL, batch TEXT NOT NULL, checked_at TEXT, PRIMARY KEY(doc,batch)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_nodes (id TEXT PRIMARY KEY,label TEXT NOT NULL,kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_reactions (
 doc TEXT NOT NULL, node TEXT NOT NULL, reaction TEXT NOT NULL, evidence TEXT NOT NULL,
 PRIMARY KEY(doc,node)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_reaction_details (
 doc TEXT NOT NULL, node TEXT NOT NULL, target TEXT NOT NULL, scope TEXT NOT NULL,
 polarity TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, reader TEXT NOT NULL,
 garment TEXT NOT NULL, PRIMARY KEY(doc,node,target,scope,polarity,start,end,reader,garment)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS monitor_reaction_details_center ON monitor_reaction_details(node,doc);
CREATE TABLE IF NOT EXISTS monitor_reading_states (
 doc TEXT PRIMARY KEY, method TEXT NOT NULL, status TEXT NOT NULL, version TEXT NOT NULL, note TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_claims (
 doc TEXT NOT NULL, claim TEXT NOT NULL, left_id TEXT NOT NULL, right_id TEXT NOT NULL,
 garment TEXT NOT NULL, item TEXT NOT NULL, relation TEXT NOT NULL, start INTEGER, end INTEGER,
 PRIMARY KEY(doc,claim)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_coverage (dataset TEXT, day TEXT, complete INTEGER,
 PRIMARY KEY(dataset,day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_inferred_claims (
 doc TEXT, claim TEXT, left_id TEXT, right_id TEXT, garment TEXT, item TEXT, relation TEXT,
 start INTEGER, end INTEGER, state TEXT, PRIMARY KEY(doc,claim)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_meta (id INTEGER PRIMARY KEY CHECK(id=1), version TEXT, counts TEXT);
CREATE TABLE IF NOT EXISTS monitor_daily_reactions(cohort TEXT, day TEXT, node TEXT, reaction TEXT,
 documents INTEGER, denominator INTEGER, percent REAL, PRIMARY KEY(cohort,day,node,reaction)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS monitor_reactions_center ON monitor_reactions(node,doc);
CREATE INDEX IF NOT EXISTS monitor_claims_left ON monitor_claims(left_id,doc);
CREATE INDEX IF NOT EXISTS monitor_claims_right ON monitor_claims(right_id,doc);
CREATE TABLE IF NOT EXISTS monitor_verifications (
 id TEXT PRIMARY KEY, version TEXT, dataset TEXT, start TEXT, end TEXT, center TEXT, result TEXT
);
"""

def use_team(root):
    root = Path(root).resolve()
    for sub in ('src', 'scripts/reaction_demo', 'scripts'):
        sys.path.insert(0, str(root / sub))
    return root

def days(first, last):
    day, last = date.fromisoformat(first), date.fromisoformat(last)
    while day <= last:
        yield day.isoformat()
        day += timedelta(days=1)

def garment_mention(node, text, a, b):
    after = text[b:b+16]
    if node=='trousers.leg_shape.straight' and re.match(r'\s*(체형|골격)',after):
        return False
    if node=='material.wool' and text[a:b]=='울' and re.match(r'\s*(엄마|아빠|언니|오빠|동생|가족|집|학교|남편|아들|딸)',after):
        return False
    return True

def reviewed_claims(parsed, row, did):
    """Add editor-checked, literal garment paths from a single attributed news excerpt."""
    body, review = row['text'], row['reviewed']
    person = review['person']
    actor = 'expression:'+person
    def mention(ident,label,kind,start,term):
        parsed['nodes'].append(dict(id=ident,label=label,type=kind))
        parsed['mentions'].append(dict(nodeId=ident,start=start,end=start+len(term)))
    mention(actor,person,'person',body.index(person),person)
    parsed['claims'] = []
    for outfit in review['outfits']:
        phrase,item=outfit['phrase'],outfit['id']
        if body.count(phrase)!=1: raise ValueError('확인한 착장 구절과 저장 문장이 다릅니다.')
        a=body.index(phrase)
        token=a+phrase.index(outfit['term'])
        mention(item,outfit['label'],'item',token,outfit['term'])
        garment=did+'@'+str(token)
        edges=[(actor,item,'wears')]
        for feature in outfit['features']:
            target=feature['id']
            mention(target,feature['label'],feature['kind'],a+phrase.index(feature['term']),feature['term'])
            edges.extend([(item,target,'has_feature'),(actor,target,'person_feature')])
        for left,right,relation in edges:
            parsed['claims'].append(dict(id=garment+'/'+left+'/'+right,garmentId=garment,
                 source=left,target=right,type=relation,start=a,end=a+len(phrase),context=dict(itemId=item),
                 state='asserted',status='supported',sentiment='mention'))
    return actor

def collection_time(value):
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def index_document(db, row, cohort, seeds, batch='archive', reviews=(), readings_cache=None, collected_at=None, voice=None):
    from evidence_graph.reader import read, concept, CROP, CROP_MEMBERS
    from common import VOCAB
    text = row['text']
    native = str(row['record_id'])
    did = cohort + '/' + row['source'] + '/' + native
    if not text.strip() or row.get('duplicate_of'):
        return
    checked_at = row.get('last_checked_at') or row.get('captured_comment_at') or row.get('observed_at') or collected_at
    previous = db.execute('SELECT batch,checked_at FROM monitor_collection_memberships WHERE doc=?',(did,)).fetchall()
    same_batch = next((v for v in previous if v[0]==batch),None)
    if same_batch is None or collection_time(checked_at)>collection_time(same_batch[1]):
        db.execute('INSERT OR REPLACE INTO monitor_collection_memberships VALUES (?,?,?)',(did,batch,checked_at))
    added = db.execute('INSERT OR IGNORE INTO monitor_documents VALUES (?,?,?,?,?,?)',
                       (did, cohort, row['day'], row['source'], native, text))
    if not added.rowcount:
        # A new snapshot refreshes an existing original, never creates a second
        # interest document. Preserve all collection memberships for scope audit.
        if not checked_at or collection_time(checked_at) <= max((collection_time(v[1]) for v in previous),default=collection_time(None)):
            return
        for table in ('monitor_reaction_details','monitor_reading_states','monitor_reactions','monitor_claims','monitor_inferred_claims','monitor_origins'):
            db.execute('DELETE FROM '+table+' WHERE doc=?',(did,))
        db.execute('UPDATE monitor_documents SET day=?,body=? WHERE id=?',(row['day'],text,did))
    source = row['source'].removesuffix('_comment')
    root = row.get('root_id') or row.get('origin_id') or native
    author = row.get('author_key')
    db.execute('INSERT INTO monitor_origins VALUES (?,?,?,?,?,?,?)',
               (did, source+'/'+author if author else None, source+'/'+str(root), row.get('record_type'),
                row.get('url'), row.get('first_observed_at'), batch))
    parsed = read(dict(row, id=did), seeds)
    checked_actor = reviewed_claims(parsed,row,did) if batch=='fashion-editorials-20261207' and row.get('reviewed') else None
    nodes = {n['id']:n for n in parsed['nodes']}
    mentions, literal_mentions = {}, []
    approved_people = {s['id'] for s in seeds if s['type']=='person'}
    for m in parsed['mentions']:
        node,a,b=m['nodeId'],m['start'],m['end']
        if (nodes[node]['type']=='person' and node not in approved_people and node!=checked_actor) or not garment_mention(node,text,a,b):
            continue
        mentions.setdefault(node,[a,b])
        literal_mentions.append(m)
    claims = [c for c in parsed['claims'] if c['status']=='supported' and c['state']=='asserted'
              and c['source'] in mentions and c['target'] in mentions]
    for c in parsed['claims']:
        if c['state']!='question' or c['status']!='inferred' or not {c['source'],c['target']}<=mentions.keys():
            continue
        garments={m['garmentId'] for m in parsed['mentions'] if m.get('garmentId')
                  and c['start']<=m['start'] and m['end']<=c['end']}
        if garments=={c['garmentId']}:
            db.execute('INSERT INTO monitor_inferred_claims VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (did,c['id'],c['source'],c['target'],c['garmentId'],c['context']['itemId'],
                        c['type'],c['start'],c['end'],c['state']))
    readings, reading_notes = literal_readings(text,nodes,literal_mentions,claims)
    sentences = list(SENTENCES.finditer(text))
    def append_reading(target,polarity,a,b,lo,reader):
        garment = garment_for(target,lo,lo+1,literal_mentions,claims,sentences)
        readings.append(dict(target=target,polarity=polarity,start=a,end=b,reader=reader,garment=garment))
    for h in row.get('hits', []):
        feature, term, quote = h.get('feature_id'), h.get('term'), h.get('quote')
        if feature not in VOCAB or not term or not quote or term not in quote:
            continue
        a = h.get('start')
        if not isinstance(a,int) or text[a:a+len(quote)] != quote:
            a = text.find(quote)
        if a < 0:
            continue
        lo = a + quote.index(term)
        if not garment_mention(feature,text,lo,lo+len(term)):
            continue
        if feature in CROP_MEMBERS:
            feature=CROP
        # A reviewed archive hit supplies a literal mention even without an asserted edge.
        nodes.setdefault(feature, concept(feature))
        mentions.setdefault(feature, [lo, lo+len(term)])
        polarity = h.get('sentiment')
        if polarity not in ('positive','negative','review'):
            continue
        # Literal, attributed reading evidence has the same contract for every origin.
        append_reading(feature,polarity,a,a+len(quote),lo,'archive')
    cached = readings_cache.lookup(row) if readings_cache else None
    cache_used = False
    if cached:
        for h in cached['result'].get('decisions',[]):
            feature = CROP if h['feature_id'] in CROP_MEMBERS else h['feature_id']
            a,b,quote = h['start'],h['end'],h['quote']
            polarity = h.get('sentiment')
            if (feature not in mentions or text[a:b]!=quote or h.get('term') not in quote
                    or polarity not in ('positive','negative','mixed','review','mention','excluded')):
                continue
            # The cached target decision replaces fallback judgments of the same
            # quote only; a model's unrelated sentiment span cannot leak in.
            readings[:] = [r for r in readings if not(r['target']==feature and a <= r['start'] and r['end'] <= b)]
            cache_used = True
            if polarity in ('mention','excluded'):
                continue
            for p in ('positive','negative') if polarity=='mixed' else (polarity,):
                append_reading(feature,p,a,b,a+quote.index(h['term']),'model_cache_'+cached['mode'])
    for review in reviews:
        node,quote,polarity=review['node'],review['quote'],review['polarity']
        a=text.find(quote)
        if node not in mentions or a<0 or polarity not in ('negative','positive'):
            raise ValueError('검토한 반응과 원문을 대조할 수 없습니다: '+did)
        readings[:] = [r for r in readings if not(r['target']==node and a <= r['start'] and r['end'] <= a+len(quote))]
        append_reading(node,polarity,a,a+len(quote),a,'review')
    details = project_readings(readings,claims,nodes)
    if voice is not None and row.get('provenance') == 'synthetic':
        # Read the archived wording and reuse its reviewed/cache evidence, then
        # store the edited body with spans pointing into that same body.
        body, position = voice.render(text, native, row['source'])
        if position is not None:
            db.execute('UPDATE monitor_documents SET body=? WHERE id=?',(body,did))
            for evidence in (*details, *claims):
                evidence['start'] = position(evidence['start'])
                evidence['end'] = position(evidence['end'])
            mentions = {node: [position(start),position(end)] for node,(start,end) in mentions.items()}
            inferred = db.execute('SELECT claim,start,end FROM monitor_inferred_claims WHERE doc=?',(did,)).fetchall()
            db.executemany('UPDATE monitor_inferred_claims SET start=?,end=? WHERE doc=? AND claim=?',
                [(position(start),position(end),did,claim) for claim,start,end in inferred])
    opinions = defaultdict(list)
    for r in details:
        opinions[r['node']].append([r['polarity'],r['start'],r['end']])
    db.executemany('INSERT INTO monitor_reaction_details VALUES (?,?,?,?,?,?,?,?,?)',
        [(did,r['node'],r['target'],r['scope'],r['polarity'],r['start'],r['end'],r['reader'],r.get('garment','')) for r in details])
    reader_method = 'cache+rules' if cache_used else 'rules'
    needs_review = bool(reading_notes) or any(r['polarity']=='review' for r in readings)
    reading_notes.append(('기존 '+('BERT·Kanana' if cached['mode']=='dual' else 'BERT')+' 대상 판독 캐시를 재사용; 나머지는 규칙 판독')
                         if cache_used else '호환 모델 캐시 미적용; 규칙 판독이며 BERT·Kanana 신규 실행 없음')
    if cache_used and cached['mode']=='fast':
        reading_notes.append('fast 캐시는 Kanana 미실행')
    db.execute('INSERT INTO monitor_reading_states VALUES (?,?,?,?,?)',
        (did,reader_method,'review_required' if needs_review else 'complete',
         READING_VERSION+(' / '+cached['version'] if cache_used else ''),' / '.join(reading_notes)))
    node_rows, reaction_rows = [], []
    for node, span in mentions.items():
        n = nodes[node]
        label = {'textile.waffle':'와플 짜임', 'tops.detail.ringer':'링거티',
                 'detail.sheer_shell':'시어쉘'}.get(node, n['label'])
        node_rows.append((node,label,n['type']))
        evidence = sorted(set(tuple(v) for v in opinions[node]))
        labels = {v[0] for v in evidence}
        polar = labels & {'positive','negative'}
        reaction = 'mixed' if len(polar)==2 else next(iter(polar), 'unknown' if labels else 'mention')
        reaction_rows.append((did,node,reaction,json.dumps(evidence or [('mention',*span)])))
    db.executemany('INSERT OR IGNORE INTO monitor_nodes VALUES (?,?,?)',node_rows)
    db.executemany('INSERT INTO monitor_reactions VALUES (?,?,?,?)',reaction_rows)
    db.executemany('INSERT INTO monitor_claims VALUES (?,?,?,?,?,?,?,?,?)',
        [(did,c['id'],c['source'],c['target'],c['garmentId'],c['context']['itemId'],c['type'],c['start'],c['end']) for c in claims])

def prepare(root=TEAM, database=DATABASE):
    root = use_team(root)
    from monitor_collection_profiles import prepare_tables,register
    from evidence_graph import interest_published as panel
    from evidence_graph.service import expressions, registry_path
    from poc_release import eligible, read_db
    corpus_root = root / 'private/local_demo'
    pointer = corpus_root/'active_corpus.json'
    active = json.loads(pointer.read_text(encoding='utf8')) if pointer.is_file() else None
    folder = (corpus_root/(active['folder'] if active else 'theme_corpus_150k')).resolve()
    if folder.parent != corpus_root.resolve(): raise ValueError('잘못된 보관본 경로입니다.')
    archive = folder / 'records.sqlite3'
    panel_path = panel.panel_path()
    manifest = json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    if active and active['sha256'] != manifest['sha256']: raise ValueError('활성 보관본 버전이 다릅니다.')
    inputs = [Path(__file__),Path(__file__).with_name('monitor_synthetic_voice.py'),Path(__file__).with_name('monitor_readings.py'),Path(__file__).with_name('monitor_collection_profiles.py'), panel_path, folder/'manifest.json', root/'scripts/evidence_graph/reader.py',
              root/'scripts/evidence_graph/interest_published.py',root/'scripts/reaction_demo/tag_reader.py',
              root/'scripts/poc_release.py',root/'fashion_mvp/collection_export/vocabulary.json',
              root/'scripts/discovery/model_bridge.py',root/'scripts/reaction_demo/model_readings.py',root/'fashion_mvp/ontology.json']
    if pointer.is_file(): inputs.append(pointer)
    mockneck=load_json(MOCKNECK_PILOT,{})
    if mockneck: inputs.append(MOCKNECK_PILOT)
    approved_news={}
    if manifest.get('sourceRegistry'):
        registry_file=folder/manifest['sourceRegistry']
        inputs.append(registry_file)
        registration=json.loads(registry_file.read_text(encoding='utf8'))
        allowed={s['id'] for s in registration['sources'] if s.get('approved')}
        approved_news={(r['source'],r['record_id']):(r['url'],r['text']) for r in registration['documents'] if r['source'] in allowed}
    captures = {}
    review_path=ROOT/'private/monitor/reviewed-reactions.json'
    reviews=defaultdict(list)
    if review_path.is_file():
        inputs.append(review_path)
        for review in json.loads(review_path.read_text(encoding='utf8')):
            reviews[review['source'],review['id']].append(review)
    for path in sorted((ROOT/'private/monitor').glob('*/capture.json')):
        content = path.read_bytes()
        captures[path.parent.name] = content
    if registry_path().is_file():
        inputs.append(registry_path())
    signature = hashlib.sha256()
    for path in inputs:
        signature.update(path.read_bytes())
    for batch, content in captures.items():
        signature.update(batch.encode())
        signature.update(content)
    with closing(read_db(archive)) as original:
        stamp = original.execute("SELECT value FROM metadata WHERE key='sha256'").fetchone()[0]
    if stamp != manifest['sha256']:
        raise ValueError('보관본과 명세의 버전이 다릅니다.')
    with closing(ReadOnlyModelCache(root/'private/local_demo/model_readings.sqlite3')) as readings_cache, closing(sqlite3.connect(database, timeout=180)) as db:
        signature.update(readings_cache.revision.encode())
        version = signature.hexdigest()
        db.executescript(SCHEMA)
        with db:
            db.execute('BEGIN IMMEDIATE')
            prepare_tables(db)
            if db.execute('SELECT 1 FROM monitor_meta WHERE version=?',(version,)).fetchone():
                return
            for table in ('monitor_profile_days','monitor_profile_documents','monitor_reaction_details','monitor_reading_states','monitor_reactions','monitor_claims','monitor_inferred_claims','monitor_collection_memberships','monitor_batches','monitor_origins','monitor_documents','monitor_nodes','monitor_coverage','monitor_daily_reactions'):
                db.execute('DELETE FROM '+table)
            people = {'주우재','민희진','제니'}
            seeds = [s for s in expressions() if s['type']!='person' or s['label'] in people]
            for name in ('주우재','민희진','제니'):
                if not any(name in s['forms'] for s in seeds):
                    seeds.append(dict(id='expression:'+name,label=name,forms=[name],type='person'))
            seeds_by_id={s['id']:s for s in seeds}
            seeds_by_id.update({s['id']:s for s in manifest.get('seeds',[])})
            seeds_by_id.update({s['id']:s for s in mockneck.get('seeds',[])})
            seeds=list(seeds_by_id.values())
            counts = defaultdict(int)
            db.execute("INSERT INTO monitor_batches VALUES ('archive','unspecified',0,NULL)")
            with closing(read_db(archive)) as original:
                voice = SyntheticVoice(text for text, in original.execute(
                    "SELECT json_extract(payload,'$.text') FROM records"))
                for payload, in original.execute('SELECT payload FROM records ORDER BY rowid'):
                    row = json.loads(payload)
                    cohort = row['provenance']
                    counts[cohort] += 1
                    registered=approved_news.get((row['source'],row['record_id']))==(row.get('url'),row['text'])
                    if cohort == 'observed' and not eligible(row) and not registered:
                        continue
                    if cohort == 'synthetic' and row['source'].startswith('sim-fashion-'):
                        cohort = 'theme'
                    if row['source'].startswith('dec-fashion-'):
                        cohort = 'expanded'
                    index_document(db,row,cohort,seeds,reviews=reviews.get((row['source'],str(row['record_id'])),()),readings_cache=readings_cache,voice=voice)
            if mockneck.get('threads'):
                batch='mockneck-demo-20261209'
                db.execute('INSERT INTO monitor_batches VALUES (?,?,0,NULL)',(batch,'synthetic'))
                for thread in mockneck['threads']:
                    day=thread['day']
                    root_id=f'mockneck-{day}-0'
                    for index,text in enumerate(thread['posts']):
                        row=dict(text=text,day=day,source='sim-mockneck',record_id=f'mockneck-{day}-{index}',
                                 root_id=root_id,author_key=f'{day}-{index}',provenance='synthetic',
                                 record_type='comment' if index else 'post')
                        index_document(db,row,'expanded',seeds,batch=batch)
                        counts['synthetic']+=1
            counts['archiveApproved'] = db.execute("SELECT count(*) FROM monitor_documents WHERE cohort='observed'").fetchone()[0]
            published = json.loads(panel_path.read_text(encoding='utf8'))
            batches = [('published-panel', published)]
            batches.extend((name,json.loads(content)) for name,content in captures.items())
            daily = []
            for batch, capture in batches:
                register(db,batch,capture)
                scope=capture.get('scope',{})
                db.execute('INSERT INTO monitor_batches VALUES (?,?,?,?)',
                    (batch,scope.get('samplingMode','unspecified'),int(scope.get('comparisonEligible') is True),capture.get('collectedAt')))
                roots = {r['root_id']:r for r in capture['documents'] if r['record_type']=='post' and r.get('root_id')}
                fixed = batch=='dcinside-mf-20261207'
                if fixed:
                    for audit in capture['days']:
                        threads = audit['threads']
                        complete = len(threads)==3 and all(t['status']=='complete' for t in threads)
                        for thread in threads:
                            r = roots.get('dcinside:mf:post:'+str(thread['id']))
                            complete = complete and r is not None and (
                                datetime.fromisoformat(r['first_observed_at'])-datetime.fromisoformat(r['published_at'])>=timedelta(hours=6))
                        daily.append(('menswear',audit['day'],int(complete)))
                for raw in capture['documents']:
                    day = (raw.get('published_at') or '')[:10]
                    if not day or day>manifest.get('cutoff','2026-12-08')[:10] or not raw['text'].strip():
                        continue
                    row = dict(raw,day=day)
                    if row['source']=='dcinside':
                        comment = row['record_type']!='post'
                        row.update(source='dcinside_comment' if comment else 'dcinside',
                                   record_id=('comment:' if comment else '')+str(row['native_id']),
                                   root_id=str(row['native_post_id']))
                    checked=reviews.get((row['source'],str(row['record_id'])),())
                    index_document(db,row,'observed',seeds,batch,checked,readings_cache,capture.get('collectedAt'))
                    if fixed:
                        root_doc = roots.get(raw['root_id'])
                        if root_doc and timedelta(0)<=datetime.fromisoformat(raw['published_at'])-datetime.fromisoformat(root_doc['published_at'])<=timedelta(hours=6):
                            index_document(db,row,'menswear',seeds,batch,checked,readings_cache,capture.get('collectedAt'))
            meta = panel.manifest(panel_path, panel.file_version(panel_path))
            ds = [d['day'] for d in meta['days']]
            windows = {day:dict(start=day,end=day) for day in ds}
            windows['current'] = dict(start=min(ds),end=max(ds))
            rows, _, _, coverage, _ = panel.load(panel_path,'all',windows,panel.latest_cutoff(panel_path))
            for row in rows:
                index_document(db,row,'panel',seeds,readings_cache=readings_cache)
            daily.extend(('panel',day,int(coverage[day])) for day in ds)
            theme = manifest['addedDesign']
            first = date.fromisoformat(theme['first'])
            last = first + timedelta(weeks=theme['weeks'],days=-1)
            daily.extend(('theme',day,1) for day in days(str(first),str(last)))
            if manifest.get('decemberDesign'):
                daily.extend(('expanded',day,int(day<manifest['cutoff'][:10])) for day in days(manifest['decemberDesign']['first'],manifest['cutoff'][:10]))
            # Unified counts include every eligible document, without origin weights.
            # A changing collection scope is not made comparable by mixing origins.
            daily.extend(('all',day,0) for day in days(*manifest['range']))
            # The combined synthetic panel changes at the theme boundaries and on channel outages.
            outages = {d for channel in manifest['design']['outages'].values() for d in channel}
            for day in days(*manifest['range']):
                phase = 2 if str(first)<=day<=str(last) else 1
                daily.append(('synthetic',day,0 if day in outages else phase))
            db.executemany('INSERT INTO monitor_coverage VALUES (?,?,?)', daily)
            db.execute("""INSERT INTO monitor_daily_reactions
                WITH grouped AS (SELECT d.cohort,d.day,r.node,r.reaction,count(*) n FROM monitor_documents d
                JOIN monitor_reactions r ON r.doc=d.id GROUP BY d.cohort,d.day,r.node,r.reaction),
                totals AS (SELECT *,sum(n) OVER(PARTITION BY cohort,day,node) total FROM grouped)
                SELECT cohort,day,node,reaction,n,total,100.0*n/total FROM totals""")
            counts['approved'] = db.execute("SELECT count(*) FROM monitor_documents WHERE cohort='observed'").fetchone()[0]
            counts['theme'] = db.execute("SELECT count(*) FROM monitor_documents WHERE cohort='theme'").fetchone()[0]
            counts['expanded'] = db.execute("SELECT count(*) FROM monitor_documents WHERE cohort='expanded'").fetchone()[0]
            counts['unified'] = db.execute("SELECT count(*) FROM monitor_documents WHERE cohort IN ('observed','synthetic','theme','expanded')").fetchone()[0]
            db.execute('INSERT OR REPLACE INTO monitor_meta VALUES (1,?,?)',(version,json.dumps(counts)))
        print('초기 신호 자료 색인', dict(counts), flush=True)

if __name__ == '__main__':
    prepare()
