"""Replay the saved originals in date order. Scenario schedules never enter scoring."""
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
import json
from pathlib import Path
import re

from poc_release import eligible, read_db
from reaction_demo.word_bounds import whole_form

DATABASE = Path(__file__).resolve().parents[2]/'private/local_demo/theme_corpus_150k/records.sqlite3'
DAY = timedelta(days=1)
LABELS = {'mhj-tee':'민희진 티셔츠','mhj':'민희진','stripe':'스트라이프 상의',
          'jwj-shell':'주우재 시어쉘 패딩','jwj':'주우재','jennie-leopard':'제니 레오파드 팬츠',
          'jennie-tee':'제니 레터링 티셔츠','jennie':'제니','bermuda':'버뮤다 기장','waffle':'와플 조직'}
FORMS = {k:re.compile(v) for k,v in {
    'mhj':r'민희진','jwj':r'주우재','jennie':r'제니',
    'mhj-tee':r'민희진(?:이 입은 |의\s*| 착장의 |\s*)(?:(?:스트라이프|줄무늬)\s*)?(?:티셔츠|티)',
    'jwj-shell':r'주우재(?:가 입은 | 착장의 |\s*)시어쉘\s*패딩',
    'jennie-leopard':r'제니(?:가 입은 | 여행 착장의 |\s*)(?:레오파드|호피)\s*(?:팬츠|바지)',
    'jennie-tee':r'제니(?:가 입은 | 착장의 |\s*)(?:길라\s*)?레터링\s*티셔츠',
}.items()}
FEATURES = {'pattern.stripe':'stripe','trousers.length.bermuda':'bermuda','textile.waffle':'waffle'}
PERIODS = {'autumn26':('2026-09-07','2026-11-29'),'summer25':('2025-06-01','2025-07-31'),
           'summer26':('2026-06-01','2026-07-31')}


def occurrences(text, key):
    for m in FORMS[key].finditer(text):
        if whole_form(text, *m.span()):
            yield m
        elif key=='mhj':
            compound=FORMS['mhj-tee'].match(text,m.start())
            if compound and whole_form(text,*compound.span()):
                yield m


def literal_mentions(text):
    return [dict(id=k,start=m.start(),end=m.end()) for k in FORMS for m in occurrences(text,k)]


def matched(row, target):
    text = row['text']
    if target in FORMS:
        m = next(occurrences(text,target),None)
        return m.span() if m else None
    for h in row['hits']:
        if FEATURES.get(h['feature_id'])!=target or (target=='stripe' and not h['item_id'].startswith('tops.')):
            continue
        a = h.get('start',-1)
        if a < 0 or text[a:a+len(h['quote'])]!=h['quote']:
            a = text.find(h['quote'])
        if a >= 0 and h['term'] in h['quote']:
            a += h['quote'].index(h['term'])
            return a,a+len(h['term'])
    return None


def stats(batch):
    authors = {(r['source'],r['author_key']) for r in batch if r['author_key']}
    roots = Counter((r['source'],r['origin_id'] or r['record_id']) for r in batch)
    return dict(documents=len(batch),authors=len(authors),origins=len(roots),largest=max(roots.values(),default=0))


def growth(before, now):
    # Same target, equal windows. No corpus-wide share or scenario label.
    return (now['documents']-before['documents']>=10 and now['documents']>=1.5*before['documents']
            and now['authors']>=max(3,before['authors']+2))


def snapshot(params):
    target=params.get('theme','mhj-tee')
    provenance=params.get('source','synthetic')
    season=params.get('period','autumn26')
    if target not in LABELS or provenance not in ('observed','synthetic') or season not in PERIODS:
        raise ValueError('테마, 자료와 기간을 확인하세요.')
    if not DATABASE.is_file():
        raise ValueError('15만 건 원문 보관본을 먼저 생성하세요.')
    bounds=PERIODS[season]
    first=date.fromisoformat(params.get('start',bounds[0]))
    last=date.fromisoformat(params.get('end',bounds[1]))
    if not date(2024,12,3)<=first<=last<=date(2026,12,2):
        raise ValueError('보관 범위 안에서 시작일과 종료일을 선택하세요.')
    days = [first+i*DAY for i in range((last-first).days+1)]
    batches={d:[] for d in days}
    available=Counter()
    with closing(read_db(DATABASE)) as db:
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        for day,payload in db.execute('SELECT day,payload FROM records WHERE day BETWEEN ? AND ? AND provenance=? ORDER BY day,rowid',
                                      (str(first),str(last),provenance)):
            row=json.loads(payload)
            if provenance=='observed' and not eligible(row):
                continue
            available[day]+=1
            span=matched(row,target)
            if span is not None:
                row['span']=span
                batches[date.fromisoformat(day)].append(row)

    def documents(lo,hi):
        return [r for i in range((hi-lo).days+1) for r in batches[lo+i*DAY]]

    # Each decision sees only its own two past windows. Follow-up is computed afterwards.
    first_signal=concentrated=peak=None
    for d in days[6:]:
        current=stats(documents(d-6*DAY,d))
        if peak is None or current['documents']>peak['documents']:
            peak=dict(day=str(d),**current)
        if provenance!='synthetic' or d<first+13*DAY:
            continue
        before=stats(documents(d-13*DAY,d-7*DAY))
        if not growth(before,current):
            continue
        value=dict(day=str(d),before=before,current=current)
        if current['origins']<3 or current['largest']>.60*current['documents']:
            if concentrated is None:
                concentrated=value
        elif first_signal is None:
            first_signal=value
    if first_signal:
        d=date.fromisoformat(first_signal['day'])
        if d+7*DAY<=last:
            old=documents(d-6*DAY,d)
            following=documents(d+DAY,d+7*DAY)
            who=lambda rows:{(r['source'],r['author_key']) for r in rows if r['author_key']}
            first_signal['next']=dict(**stats(following),newAuthors=len(who(following)-who(old)))
    points=[]
    for d in days:
        batch=batches[d]
        # Show examples from different original threads where possible.
        examples=[];seen=set()
        for r in batch:
            key=(r['source'],r['origin_id'])
            if key in seen: continue
            seen.add(key)
            examples.append(dict(id=r['source']+':'+r['record_id'],text=r['text'],span=r['span'],source=r['source']))
            if len(examples)==3: break
        points.append(dict(day=str(d),**stats(batch),available=available[str(d)],examples=examples))
    return dict(theme=target,label=LABELS[target],source=provenance,period=season,range=[str(first),str(last)],
                totals={k:int(meta[k]) for k in ('total','observed','synthetic')},points=points,
                signal=first_signal,concentrated=concentrated,peak=peak,periodStats=stats(documents(first,last)))
