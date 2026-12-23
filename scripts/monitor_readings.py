"""Literal reaction readings and read-only reuse of the existing local model cache.

Rules are a fallback, not a claim that BERT/Kanana ran. Every projected reaction
retains its original target and exact quote; proximity alone never creates an edge.
"""
from collections import defaultdict
import json
from pathlib import Path
import re
import sqlite3

VERSION = 'monitor-target-readings-v1'
SENTENCES = re.compile(r'[^.!?。！？\n]+[?？]?')
CONTRAST = re.compile(r'지만\s*|반면(?:에)?\s*|그런데\s*|근데\s*')
NOUN = r'(?:핏|겉감|디자인|소재|짜임|무늬|디테일|패턴|기장|부분|자체)'
LEAD = re.compile(r'^\s*(?:'+NOUN+r'\s*)?(?:이랑|이라서|이라|라서|자체가|쪽이|이|가|도|은|는|을|를|만|라)?\s*')
MODIFIERS = re.compile(r'^(?:(?:제일|특히|진짜|너무|엄청|개인적으로|은근히|생각보다|완전|정말|넘|좀|조금|딱|약간|되게|꽤|살짝|참|저는|나는)\s*){0,6}')
CONTEXT = re.compile(r'^(?:윤기가 은은해서|먼지가 붙는 점은|격식 있는 날에 입기|목 부분이 뻣뻣해서|목을 덮는 높이가|줄 간격이|허벅지 여유가|입체적인 표면이|잔잔한 골이|무거워서|단추가 자꾸 풀려서|연결 부분이 목에 닿아|떼어낼 수 있어서)\s*')
QUESTION = re.compile(r'[?？]|(?:인가요|일까요|을까요|을까|는지|은지|을지|던가요|나요)\s*$')
PRICE = re.compile(r'^(?:(?:가격|값)(?:이|은|도)?\s*)?(?:비싸|비싼|비쌈|너무\s*비싸)|^(?:돈(?:이)?\s*아깝|가성비(?:가|는)?\s*(?:별로|나쁘))')
PRODUCT_CAUSE = re.compile(r'^(?:(?:충전재|솜)(?:이|가)?\s*(?:심하게\s*)?뭉쳐서|(?:안쪽|속|이너)(?:이|가)?\s*(?:너무\s*|다\s*)?(?:비쳐서|보여서)|겉감(?:이|은)?\s*(?:너무\s*)?얇아서)\s*')
PRODUCT_COMPLAINT = re.compile(r'^(?:(?:충전재|솜)(?:이|가)?\s*뭉(?:침|치는\s*(?:문제|현상))(?:이|은|도)?\s*(?:너무\s*|정말\s*)?(?:심해|심하|심함|짜증|불편|싫)|(?:안\s*(?:사요|삼|살래|삽니다|산다)))')
SHEER_REFERENT = re.compile(r'^\s*(?:(?:겉감|안쪽|속|충전재)(?:이|은|가|도)?\s*(?:다\s*)?(?:보여서|보이니|보이는\s*(?:모습|점)(?:이|은)?|비쳐서|비치니|비치는\s*(?:모습|점)(?:이|은)?)|(?:비치는\s*(?:건|것|정도)|비침)(?:이|은|는|도)?|겉감(?:이|은|도)?)\s*')
GENERIC_REFERENCE = re.compile(r'^\s*(?:이거|그거|이것|그것|그\s*옷)(?:이|가|는|은|도)?\s*')


def predicate(tail, allow_price=False):
    """Read a predicate immediately attached to the named target, not any emotion."""
    from tag_reader import direction
    tail = LEAD.sub('', tail, count=1)
    tail = CONTEXT.sub('', tail, count=1)
    tail = MODIFIERS.sub('', tail, count=1)
    if QUESTION.search(tail):
        return 'mention'
    if allow_price:
        tail = PRODUCT_CAUSE.sub('',tail,count=1)
        tail = MODIFIERS.sub('',tail,count=1)
        if PRODUCT_COMPLAINT.match(tail):
            return 'mention' if re.search(r'지\s*않|진\s*않',tail) else 'negative'
    if allow_price and PRICE.match(tail):
        return 'mention' if re.search(r'지\s*않|진\s*않|다는\s*건\s*아니', tail) else 'negative'
    return direction(tail)


def sentence_at(sentences, position):
    return next((i for i,s in enumerate(sentences) if s.start() <= position < s.end()), None)


def garment_for(target, start, end, mentions, claims, sentences):
    """Bind an evaluation only to a unique asserted garment, including a repeated detail."""
    local = {m['garmentId'] for m in mentions if m['nodeId']==target and m.get('garmentId')
             and start <= m['start'] < end}
    local.update(c['garmentId'] for c in claims if c['type'] in ('has_feature','has_brand')
                 and target in (c['source'],c['target']) and c['start'] <= start < c['end'])
    if len(local)==1:
        return next(iter(local))
    if local:
        return ''
    # Repeating a feature in the immediately following sentence can refer back to
    # one garment. Multiple garments, or an intervening sentence, stop projection.
    index = sentence_at(sentences,start)
    if index is None or index==0:
        return ''
    prev = sentences[index-1]
    prior = {c['garmentId'] for c in claims if c['type']=='has_feature' and c['target']==target
             and prev.start() <= c['start'] < prev.end()}
    if len(prior)==1:
        return next(iter(prior))
    previous = [m for m in mentions if prev.start() <= m['start'] < prev.end()]
    repeated = [m for m in previous if m['nodeId']==target]
    if not prior and repeated and not any(m.get('garmentId') for m in previous):
        return garment_for(target,repeated[0]['start'],repeated[0]['end'],mentions,claims,sentences)
    return ''


def literal_readings(text, nodes, mentions, claims):
    sentences = list(SENTENCES.finditer(text))
    readings, notes = [], []
    mentions = sorted(mentions,key=lambda m:(m['start'],m['end'],m['nodeId']))

    def add(target, polarity, start, end, garment=''):
        if polarity not in ('positive','negative','review'):
            return
        readings.append(dict(target=target,polarity=polarity,start=start,end=end,
                             garment=garment,reader='rules'))

    for m in mentions:
        target, a, b = m['nodeId'],m['start'],m['end']
        i = sentence_at(sentences,a)
        if i is None:
            continue
        end = sentences[i].end()
        # An intervening named target owns its own predicate. No all-sentence
        # polarity copying, including when the two targets share a garment.
        end = min([end]+[v['start'] for v in mentions if b <= v['start'] < end and v['nodeId']!=target])
        tail = text[b:end]
        allow_price = nodes[target]['type'] in ('brand','item','product')
        cuts = list(CONTRAST.finditer(tail))
        first_end = cuts[0].start() if cuts else len(tail)
        first = tail[:first_end]
        # "... 때문이 아니라" explicitly rejects that feature as the reason.
        if re.search(r'때문[이은]?\s*아니|때문이\s*아니|아니라',first):
            continue
        garment = garment_for(target,a,end,mentions,claims,sentences)
        add(target,predicate(first,allow_price),a,b+first_end,garment)
        for j,cut in enumerate(cuts):
            left = cut.end()
            right = cuts[j+1].start() if j+1<len(cuts) else len(tail)
            part = tail[left:right]
            ref = SHEER_REFERENT.match(part) if target=='detail.sheer_shell' else None
            remaining = part[ref.end():] if ref else part
            # A bare second predicate has the same target. A new subject like
            # "가격" does not become a detail's evaluation.
            add(target,predicate(remaining,allow_price),b+left,b+right,garment)

    # Resolve a literal description of transparency to a single previously named
    # sheer detail. These phrases are evidence; "비친다" by itself is not negative.
    for i,sentence in enumerate(sentences):
        if i==0 or any(sentence.start() <= m['start'] < sentence.end() for m in mentions):
            continue
        quote = sentence.group()
        ref = SHEER_REFERENT.match(quote)
        generic = GENERIC_REFERENCE.match(quote)
        if not ref and not generic:
            continue
        prior = sentences[i-1]
        previous = [m for m in mentions if prior.start() <= m['start'] < prior.end()]
        targets = {m['nodeId'] for m in previous if nodes[m['nodeId']]['type'] not in ('person','brand','item')}
        garments = {m['garmentId'] for m in previous if m.get('garmentId')}
        if ref:
            targets &= {'detail.sheer_shell'}
        if len(targets)!=1 or len(garments)>1:
            if predicate(quote[(ref or generic).end():],True) in ('positive','negative'):
                notes.append('지시 표현의 평가 대상을 한 옷·속성으로 특정하지 못함')
            continue
        target = next(iter(targets))
        tail = quote[(ref or generic).end():]
        polarity = predicate(tail,allow_price=bool(ref))
        garment = garment_for(target,sentence.start(),sentence.end(),mentions,claims,sentences)
        add(target,polarity,sentence.start(),sentence.end(),garment)
        # Only a recognizable conflict is held for review. We do not purport to
        # infer arbitrary sarcasm, nor count its conventional praise as certain.
        if polarity=='negative' and re.search(r'참\s*(?:좋|예[쁘뻐])',prior.group()):
            for reading in readings:
                if reading['target']==target and prior.start() <= reading['start'] < sentence.end():
                    reading['polarity']='review'
            notes.append('반어 가능성이 있는 상반된 구절은 판독 검토 필요')
    return readings, sorted(set(notes))


def project_readings(readings, claims, nodes):
    """Aggregate product-related brand reactions without asserting brand preference."""
    by_garment = defaultdict(list)
    for c in claims:
        by_garment[c['garmentId']].append(c)
    details = []
    for r in readings:
        target = r['target']
        details.append(dict(r,node=target,scope='direct'))
        garment = r.get('garment','')
        if not garment or nodes[target]['type'] in ('person','brand'):
            continue
        edges = by_garment[garment]
        # Proof that the original target belongs to this garment is mandatory.
        features = [c for c in edges if c['type']=='has_feature' and c['target']==target]
        items = {c['source'] for c in edges if c['type'] in ('has_brand','has_feature')}
        if target not in items and not features:
            continue
        related = set(items if features else ())
        related.update(c['target'] for c in edges if c['type']=='has_brand')
        for node in sorted(related-{target}):
            if nodes[node]['type'] in ('item','brand'):
                details.append(dict(r,node=node,scope='garment_related'))
    unique = {(r['node'],r['target'],r['scope'],r['polarity'],r['start'],r['end'],r['reader'],r.get('garment','')):r for r in details}
    return list(unique.values())


class ReadOnlyModelCache:
    """Reuse compatible local BERT/Kanana results; never queue or run inference."""
    def __init__(self, path):
        from discovery import model_bridge
        self.bridge = model_bridge
        self.path = Path(path)
        self.models = [model_bridge.reader(mode,self.path) for mode in ('dual','fast')]
        self.db = None
        self.known = set()
        self.revision = json.dumps([m.VERSION for m in self.models])+' / missing'
        if self.path.is_file():
            self.db = sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True)
            self.db.row_factory=sqlite3.Row
            self.known = {(r[0],str(r[1])) for r in self.db.execute('SELECT DISTINCT source,record_id FROM readings')}
            self.revision = json.dumps([m.VERSION for m in self.models])+json.dumps([tuple(r) for r in self.db.execute(
                'SELECT version,status,count(*),max(updated_at) FROM readings GROUP BY version,status ORDER BY version,status')])

    def close(self):
        if self.db:
            self.db.close()

    def lookup(self, record):
        if not self.db or (record['source'],str(record['record_id'])) not in self.known:
            return None
        current = self.bridge.original(dict(record,id=record.get('id','monitor-cache'),
                                            provenance=record.get('provenance','observed')))
        for model in self.models:
            candidates = self.db.execute('SELECT * FROM readings WHERE source=? AND record_id=? AND version=? AND status=\'complete\' ORDER BY updated_at DESC',
                                         (current['source'],str(current['record_id']),model.VERSION))
            for saved in candidates:
                previous = json.loads(saved['input_json'])
                # Source origin is audit metadata, never a sentiment criterion.
                if not all(previous.get(k,'')==current.get(k,'') for k in ('text','parent_context','day')):
                    continue
                if model.candidates(previous)!=model.candidates(current):
                    continue
                result = json.loads(saved['result_json'] or '{}')
                if self.bridge.valid_result(current,result,model):
                    return dict(result=result,mode=model.MODE,version=model.VERSION,key=saved['key'])
        return None
