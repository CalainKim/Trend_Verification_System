"""Append a reproducible December edition without altering the frozen 150k archive.

Scenario schedules are generation inputs, never labels used by the monitor.
All document origins use the same runtime reader and count once per target.
"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'private/local_demo/theme_corpus_150k'
DEST = BASE.with_name('december_20261208_v2')
SOURCE_FILE = Path(__file__).with_name('sources_20261208.json')
FIRST = date(2026, 11, 11)
CUTOFF = '2026-12-08T13:05:00+09:00'
SEED = 20261208
# Four weeks ending December 8. A range of situations, not desired verdicts.
DESIGNS = {
    'sheer_product': (3200, [1,2,5,12], '한 착장 상품에 집중된 시어쉘 관심'),
    'sheer_others': (1800, [1,2,4,10], '다른 브랜드와 옷에서도 확인하는 겉감'),
    'brand_breadth': (1000, [2,3,4,7], '살로몬의 다른 품목 관심'),
    'corduroy': (2600, [3,5,7,10], '계절 소재와 다른 핏, 셔츠와 바지'),
    'velvet': (1500, [1,1,3,9], '새롭게 늘어나는 벨벳 관심'),
    'highneck': (1800, [2,3,5,8], '하이넥의 보온과 목 불편 반응'),
    'layering': (1600, [2,3,4,8], '후드 집업을 이너로 추천하는 조합'),
    'henley_reply': (1000, [2,2,3,5], '코디 요청과 헨리넥 셔츠 추천 답글'),
    'steady_stripe': (1800, [5,5,5,5], '꾸준한 스트라이프 관심'),
    'steady_wide': (1400, [5,5,5,5], '꾸준한 와이드 핏 관심'),
    'steady_waffle': (1000, [5,5,5,5], '꾸준한 와플 짜임 관심'),
    'declining': (900, [9,6,3,1], '버뮤다 관심 감소'),
    'thread_spike': (1000, [1,1,2,12], '한 원글에 집중되는 레터링 댓글'),
    'negative_growth': (900, [1,2,4,9], '불편 평가가 늘어나는 탈부착 후드'),
    'new_expression': (21, [0,0,0,1], '소수 원문에서 발견하는 새 표현'),
    'single_expression': (1, [0,0,0,1], '에이투 한 문장'),
    'ambiguous': (300, [1,1,1,1], '비교문, 모호한 답글, 착용 부정'),
    'name_only': (200, [1,2,3,4], '시어쉘 상품명만 언급'),
    'person_unrelated': (300, [1,1,1,1], '인물 언급과 별개 옷 후기'),
    'background': (2000, [1,1,1,1], '일반 구매 질문과 무속성 배경 문서'),
}
BRANDS = ('살로몬','아르켓','유니클로','무신사 스탠다드','코스','스파오')
SEEDS = [dict(id='brand:'+x,label=x,type='brand',forms=[x]) for x in (*BRANDS,'롱샴')]
SEEDS += [dict(id='expression:'+x,label=x,type='person',forms=[x]) for x in ('주우재','민희진','제니','기은세','최지우')]
SEEDS += [dict(id='expression:에이투',label='에이투',type='expression',forms=['에이투']),
          dict(id='expression:스노우레이어',label='스노우레이어',type='expression',forms=['스노우레이어'])]
SEEDS += [dict(id='detail.sheer_shell',label='시어쉘 겉감',type='detail',forms=['시어쉘'],
               definition='은은하게 비치는 겉감',items=['outerwear.puffer','outerwear.jacket'],
               contextPattern=r'시어쉘\s*겉감|(?:은은하게\s*)?비치는\s*시어쉘',
               replaces='outerwear.market_name.sheer_shell')]
OPENINGS = ('출근 전에 입어봤어요','주말에 매장에서 비교했어요','집에 있던 옷과 맞춰봤어요','산책할 때 입어봤어요',
            '사진과 실제 느낌을 비교했어요','친구와 이야기하다 적어봐요','이번에 받은 옷을 확인했어요','옷장 정리하면서 살펴봤어요')
ENDS = ('소매를 접었을 때도 확인했어요','작은 사이즈도 궁금해요','길이가 다른 것도 보고 있어요','지퍼를 잠갔을 때도 봤어요',
        '밝은 곳에서 한 번 더 비교했어요','어두운 곳에서는 느낌이 달랐어요','평소 입는 이너와 맞춰봤어요','움직일 때의 모습도 확인했어요',
        '가격과 세탁 방법도 찾아봤어요','반품 전에 한 번 더 입어볼게요','앉았을 때 모습도 봤어요','다른 색도 비교해 보고 싶어요')
SCENES = ('매장 거울에서','창가에서','실내 조명에서','밖에 나가서','사진을 확대해서','영상으로 움직임을 보며')
COLORS = ('검정','아이보리','회색','네이비','브라운','카키','베이지','버건디')

def allocate(total, weights):
    counts = [total*w//sum(weights) for w in weights]
    for i in sorted(range(len(weights)),key=lambda i:-(total*weights[i]%sum(weights)))[:total-sum(counts)]:
        counts[i] += 1
    return counts

def sentence(topic, rng, index):
    brand, color = rng.choice(BRANDS), rng.choice(COLORS)
    feel = rng.choice(('좋아요','불편해요','예뻐요','조금 아쉬워요','사진으로만 확인했어요'))
    if topic == 'sheer_product':
        return rng.choice((
            f'주우재가 입은 살로몬 패딩은 은은하게 비치는 시어쉘 겉감이에요. 시어쉘 겉감이 {feel}.',
            f'주우재가 입은 살로몬 패딩의 시어쉘 겉감은 안쪽 충전재가 은은하게 비쳐요. {color} 색으로 보고 있어요.',
            '주우재가 입은 살로몬 패딩을 봤어요. 은은하게 비치는 시어쉘 겉감이 마음에 들어서 비슷한 옷도 찾고 있어요.',
            '주우재가 입은 살로몬 패딩은 시어쉘 겉감이네요. 비치는 겉감 때문이 아니라 짧은 기장이 마음에 들어요.'))
    if topic == 'sheer_others':
        return f'{brand} 패딩은 은은하게 비치는 시어쉘 겉감이에요. {rng.choice(("다른 회사 옷에서도 이 겉감이 궁금해요","충전재가 비치는 모습이 좋아요","안쪽이 보여서 저는 불편해요","빛에 따라 비치는 정도를 살펴봤어요"))}.'
    if topic == 'brand_breadth':
        return f'살로몬 {rng.choice(("재킷","바지","셔츠"))}도 찾아봤어요. {color} 색이 {feel}.'
    if topic == 'corduroy':
        return rng.choice((f'{brand} 바지의 코듀로이 소재와 {rng.choice(("부츠컷","와이드","스트레이트"))} 핏이 {feel}.',
                           f'{brand} 셔츠의 코듀로이 소재는 잔잔한 골이 {feel}.'))
    if topic == 'velvet':
        return f'{brand} {rng.choice(("재킷","코트","바지"))}의 벨벳 소재는 {rng.choice(("윤기가 은은해서 좋아요","빛을 받으면 결이 달라 보여요","먼지가 붙는 점은 불편해요","격식 있는 날에 입기 좋아요"))}.'
    if topic == 'highneck':
        return f'{brand} 코트의 하이넥 디자인은 {rng.choice(("목을 감싸서 따뜻해요","목 부분이 뻣뻣해서 불편해요","목을 덮는 높이가 좋아요","여미면 얼굴에 닿는지 보고 있어요"))}.'
    if topic == 'layering':
        return rng.choice(('코트 안에 후드 집업을 이너로 추천해요. 후드 집업은 얇은 두께가 좋아요.',
                           '봄버 재킷 안에 후드 집업을 입어보세요. 겹쳐 입으면 어깨가 불편할 수도 있어요.',
                           '코트와 후드 집업을 함께 입었어요. 후드 집업의 지퍼를 열면 움직이기 편해요.'))
    if topic == 'henley_reply':
        return '코트 코디를 추천해 주세요.' if index%4==0 else rng.choice((
            '코트 안에 헨리넥 셔츠를 이너로 입어보세요.',
            '헨리넥 셔츠를 이너로 추천해요. 목 부분 단추가 포인트라 좋아요.',
            '코트와 헨리넥 셔츠 조합이 좋을 듯해요. 아직 입어보지는 않았어요.'))
    if topic == 'steady_stripe': return f'{brand} {rng.choice(("티셔츠","셔츠"))}의 스트라이프 무늬는 줄 간격이 {feel}.'
    if topic == 'steady_wide': return f'{brand} 바지의 와이드 핏은 허벅지 여유가 {feel}.'
    if topic == 'steady_waffle': return f'{brand} 셔츠의 와플 짜임은 입체적인 표면이 {feel}.'
    if topic == 'declining': return f'버뮤다 바지를 다시 꺼내봤어요. {rng.choice(("요즘은 추워서 손이 덜 가네요","실내에서는 입을 만해요","당분간 긴바지를 찾으려고요"))}.'
    if topic == 'thread_spike': return f'제니가 입은 레터링 티셔츠를 봤어요. 같은 글에 댓글 남겨요. 글씨 크기가 {feel}.'
    if topic == 'negative_growth': return f'{brand} 패딩의 탈부착 후드는 {rng.choice(("무거워서 불편해요","단추가 자꾸 풀려서 싫어요","연결 부분이 목에 닿아 불편해요","떼어낼 수 있어서 좋아요"))}.'
    if topic == 'new_expression': return f'요즘 스노우레이어라는 표현을 봤어요. {rng.choice(("어떤 디자인을 뜻하나요?","겹쳐 입는다는 뜻인지 궁금해요.","하얀 겉감을 말하는 건가요?"))}'
    if topic == 'single_expression': return '요즘은 에이투 디자인이 예쁜 듯.'
    if topic == 'ambiguous': return rng.choice(('코트보다 셔츠의 헨리넥이 좋아요.','그거 예쁘네요. 어떤 옷인지는 모르겠어요.',
                         '주우재가 입은 패딩이 아니에요. 착용자를 잘못 알았어요.','스트라이프 셔츠와 코트를 봤어요. 그건 좀 불편했어요.'))
    if topic == 'name_only': return '시어쉘 패딩이라는 상품명을 봤어요. 겉감이 비치는지는 설명에 없었어요.'
    if topic == 'person_unrelated': return '주우재 이름을 패션 기사에서 봤어요. 제 옷 후기는 별개예요. 와플 셔츠의 짜임이 좋아요.'
    return rng.choice(('배송이 언제 시작되는지 궁금해요.','사이즈표와 실제 치수가 같은가요?','재입고 알림을 신청했어요.',
                       '세탁 방법을 먼저 확인했어요.','옷장을 정리했어요.','교환 접수 방법을 찾아봤어요.'))

def generate():
    rng=random.Random(SEED)
    records=[]
    for topic,(total,weights,_) in DESIGNS.items():
        for week,count in enumerate(allocate(total,weights)):
            roots={}
            # Leave the incomplete last day after noon out of the input entirely.
            seconds=7*86400-(12*3600 if week==3 else 0)
            for n,second in enumerate(sorted(rng.randrange(seconds) for _ in range(count))):
                when=datetime.combine(FIRST+timedelta(weeks=week),datetime.min.time(),timezone(timedelta(hours=9)))+timedelta(seconds=second)
                channel=0 if topic=='thread_spike' else rng.randrange(3)
                source=('dec-fashion-look','dec-fashion-review','dec-fashion-style')[channel]
                rid=f'dec08-{topic}-{week}-{n:05}'
                root=rid
                if topic=='thread_spike': root=f'dec08-{topic}-{week}-00000'
                elif topic=='henley_reply' and n%4: root=f'dec08-{topic}-{week}-{n-n%4:05}'; source=roots[root]
                elif topic!='henley_reply' and roots and rng.random()<.22: root=rng.choice(list(roots)[-12:]); source=roots[root]
                if root==rid: roots[rid]=source
                body=sentence(topic,rng,n)
                if topic not in ('single_expression','new_expression','henley_reply','ambiguous','name_only'):
                    body=f'{rng.choice(OPENINGS)}. {rng.choice(SCENES)} {body} {rng.choice(ENDS)}.'
                author=f'user-{rng.randrange(8 if topic=="thread_spike" else 6000):04}'
                records.append(dict(provenance='synthetic',source=source,record_id=rid,origin_id=root,
                    parent_id=root if root!=rid else None,author_key=author,published_at=when.isoformat(),day=str(when.date()),
                    record_type='comment' if root!=rid else 'review' if source.endswith('review') else 'post',
                    url='',text=body,first_observed_at=CUTOFF,reading=dict(status='pending',method='shared_reader'),
                    audit=dict(scenario=topic,generator='december-v1',seed=SEED)))
    return sorted(records,key=lambda r:(r['published_at'],r['record_id']))

def news(registry):
    allowed={s['id']:s for s in registry['sources'] if s['approved']}
    rows=[]
    for doc in registry['documents']:
        src=allowed[doc['source']]
        if len(doc['text'].split())>25: raise ValueError('Excerpt exceeds 25 words')
        if doc['day']>CUTOFF[:10]: raise ValueError('Future article')
        rows.append(dict(doc,provenance='observed',published_at=doc['day'],date_precision='day',
                         origin_id=doc['record_id'],record_type='article_excerpt',first_observed_at=registry['checkedAt'],
                         source_registration=src,collection_method='verified_short_excerpt',
                         reading=dict(status='pending',method='shared_reader')))
    return rows

def build():
    registry=json.loads(SOURCE_FILE.read_text(encoding='utf8'))
    base=json.loads((BASE/'manifest.json').read_text(encoding='utf8'))
    if base['total']!=150000: raise ValueError('Expected frozen 150k base')
    additions=generate()+news(registry)
    definition=hashlib.sha256(Path(__file__).read_bytes()+SOURCE_FILE.read_bytes()).hexdigest()
    if DEST.exists():
        prior=json.loads((DEST/'manifest.json').read_text(encoding='utf8'))
        if prior.get('definitionSha256')!=definition: raise ValueError('Edition exists with different inputs; create a new edition')
        return prior
    with TemporaryDirectory(dir=DEST.parent) as temp:
        stage=Path(temp)/'edition'; stage.mkdir()
        (stage/'source_registry.json').write_text(json.dumps(registry,ensure_ascii=False,indent=2),encoding='utf8')
        original=hashlib.sha256(); combined=hashlib.sha256(); counts=Counter(); sources=Counter()
        with sqlite3.connect(stage/'records.sqlite3') as db, (stage/'records.jsonl').open('wb') as out:
            db.executescript('CREATE TABLE records(day TEXT NOT NULL,provenance TEXT NOT NULL,payload TEXT NOT NULL);CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);')
            def append(line,row):
                out.write(line);combined.update(line);counts[row['provenance']]+=1;sources[row['source']]+=1
                db.execute('INSERT INTO records VALUES (?,?,?)',(row['day'],row['provenance'],line.decode('utf8').rstrip('\r\n')))
            with (BASE/'records.jsonl').open('rb') as original_file:
                for line in original_file: original.update(line);append(line,json.loads(line))
            if original.hexdigest()!=base['sha256'] or sum(counts.values())!=150000: raise ValueError('Base archive changed')
            for row in additions: append((json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf8'),row)
            meta=dict(base,total=sum(counts.values()),**counts,sources=dict(sources),sha256=combined.hexdigest(),
                      edition='december-20261208-v2',baseSha256=base['sha256'],baseRecords=150000,
                      definitionSha256=definition,range=[base['range'][0],CUTOFF[:10]],cutoff=CUTOFF,
                      addedDecember=len(additions),sourceRegistry='source_registry.json',seeds=SEEDS,
                      decemberDesign=dict(seed=SEED,first=str(FIRST),cutoff=CUTOFF,scenarios=DESIGNS),
                      runtimePolicy='unified_equal_documents',auditOnlyProvenance=True)
            db.execute('CREATE INDEX records_day ON records(day)')
            db.executemany('INSERT INTO metadata VALUES (?,?)',[(k,str(meta[k])) for k in ('sha256','total','observed','synthetic')])
        db.close()
        (stage/'manifest.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf8')
        os.rename(stage,DEST)
    return meta

def main():
    meta=build()
    pointer=DEST.parent/'active_corpus.json'
    temporary=pointer.with_suffix('.tmp')
    temporary.write_text(json.dumps(dict(folder=DEST.name,sha256=meta['sha256'],policy='unified_equal_documents'),indent=2),encoding='utf8')
    os.replace(temporary,pointer)
    print(json.dumps(dict(folder=str(DEST),total=meta['total'],added=meta['addedDecember'],sha256=meta['sha256']),ensure_ascii=False))

if __name__=='__main__': main()
