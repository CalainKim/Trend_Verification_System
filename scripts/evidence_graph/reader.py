"""Literal relation candidates. Every garment occurrence keeps its own identity.

No graph-wide joins, inherited parent targets, network calls or model execution.
Offsets use Unicode code points, relative to the immutable original version.
"""
from functools import lru_cache
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/reaction_demo'))
from common import VOCAB, ITEMS
from tag_reader import (lexicons, tokens, boundary, applicable, direction, normalized,
                        garment_terms, compound_spellings)
from word_bounds import whole_form
from discovery.store import digest

VERSION = 'evidence-relations-v8-defined-attributes'
CLAUSES = re.compile(r'[^.!?。！？\n,，;；]+[?？]?')
PERSON = re.compile(r'(?<![가-힣A-Za-z])([가-힣]{2,5})(?:\s*님)?(?:가|이|의)\s*(?:(?:입|신|착용|착장)|(?:사진|영상)\s*속|[^.!?。！？\n]{0,35}(?:입었다|입었|입고|착용했다))')
STOP_PEOPLE = {'제가', '내가', '본인', '친구', '모델', '사람', '누가', '누군가', '우리가', '아이가', '사진', '패딩', '셔츠'}
STATE_LABELS = {'asserted':'원문 서술', 'question':'문의', 'denied':'부정', 'retracted':'철회', 'unresolved':'관계 미확인'}
RELATIONS = {'wears':'착용 서술', 'has_feature':'특징', 'has_brand':'브랜드', 'named':'명칭',
             'related':'같은 옷에서 언급', 'person_feature':'착용 옷의 특징', 'person_brand':'착용 옷의 브랜드'}

# The dictionary gives the same length separate applicability rules for tops,
# outerwear and trousers. Preserve those IDs on each claim; count the common
# concept once per document across garments.
CROP = 'shared:length:crop'
CROP_MEMBERS = frozenset(('tops.length.crop','outerwear.length.crop','trousers.length.cropped'))
CROP_TEE = re.compile(r'(?<![가-힣A-Za-z])크롭\s*(티셔츠|티)(?=$|[\s.,!?。！？]|(?:가|는|를|로|와|의|도|에|만|였|인|예|다|라|이))')


def concept(ident, label=None, kind=None):
    if ident == CROP:
        return dict(id=ident,label='크롭',type='length',dictionary=True,memberIds=sorted(CROP_MEMBERS))
    entry = VOCAB.get(ident, {})
    return dict(id=ident, label=label or entry.get('label', ident),
                type=kind or ('item' if ident in ITEMS else entry.get('axis', 'expression')),
                dictionary=ident in VOCAB)


def target_node(target):
    if target.get('kind') == 'expression':
        return target.get('registeredConceptId') or 'expression:' + normalized(target.get('expression') or target['label'])
    return target.get('productId') and 'product:' + str(target['productId']) or target.get('featureId') or target.get('itemId')


def read(record, expressions=()):
    body = record.get('text', record.get('body', ''))
    did = record['id']; nodes = {}; mentions = []; claims = []; pending = {}; garment_items = {}
    extra = list(expressions)
    definitions = {e['id']:e for e in extra if e.get('items') and e.get('definition')}
    for hit in record.get('reading', {}).get('hits', []):
        t = hit.get('target', {})
        if t.get('kind') in ('expression', 'product'):
            extra.append(dict(id=target_node(t), label=t.get('label') or hit.get('term'),
                              type=t.get('entityType', t['kind']), forms=[hit.get('term') or t.get('label')]))

    def add_node(n):
        if n.get('id') and n.get('label'):
            if n['id'] in nodes and nodes[n['id']]['type']=='person' and n['type']=='expression':return
            nodes[n['id']] = n

    def claim(a, b, relation, garment, start, end, state='asserted', status='supported', sentiment='mention'):
        if a == b: return
        key = digest([did, garment, a, b, relation, start, end, state])[:24]
        claims.append(dict(id='rel-'+key, source=a, target=b, type=relation, label=RELATIONS[relation],
            garmentId=garment, documentId=did, start=start, end=end, quote=body[start:end],
            state=state, status=status, sentiment=sentiment, reader=VERSION,
            context=dict(itemId=garment_items[garment],itemLabel=concept(garment_items[garment])['label'])))

    for part in CLAUSES.finditer(body):
        text = part[0]; base = part.start()
        garment_hits, detail_hits = garment_terms(text, relaxed=True)
        clothes = [(next(iter(ids)), base+a, base+b) for ids,_,a,b in garment_hits if len(ids)==1]
        features = []
        for ids,_,a,b in detail_hits:
            if any(start==base+a and end==base+b for _,start,end in clothes):
                continue  # A plain garment noun by itself does not assert a separate form.
            if ids and ids <= CROP_MEMBERS:
                features.append((CROP,base+a,base+b))
            elif len(ids)==1:
                features.append((next(iter(ids)),base+a,base+b))
            elif len({item for item,_,_ in clothes})==1:
                # Resolve a shared spelling only against the one explicit garment type.
                supported=ids & set(applicable(clothes[0][0]))
                if len(supported)==1: features.append((next(iter(supported)),base+a,base+b))
        compound_tees = {}
        for match in CROP_TEE.finditer(text):
            tee = ('tops.tshirt',base+match.start(1),base+match.end(1))
            if tee not in clothes: clothes.append(tee)
            compound_tees[tee[1]] = (base+match.start(),base+match.end())
            name='expression:크롭티'
            add_node(concept(name,'크롭티','expression'))
            mentions.append(dict(id='mention-'+digest([did,name,base+match.start()])[:24],nodeId=name,
                                 start=base+match.start(),end=base+match.end()))
        actors = []
        for m in PERSON.finditer(text):
            name = m[1]
            if name not in STOP_PEOPLE:
                ident = next((e['id'] for e in extra if name in (e.get('forms') or [e['label']])), 'expression:'+normalized(name))
                add_node(concept(ident,name,'person')); actors.append((ident,base+m.start(1),base+m.end(1)))
        known = []
        for entry in extra:
            if did in entry.get('excludedDocs',[]):continue
            if entry.get('contextPattern') and not re.search(entry['contextPattern'],text):continue
            for form in entry.get('forms') or [entry['label']]:
                if not form: continue
                if entry.get('type') == 'expression' and normalized(form) in compound_spellings():
                    continue
                for m in re.finditer(re.escape(form), text):
                    if entry.get('type')=='expression' and not whole_form(text,m.start(),m.end()):
                        continue
                    if entry.get('type')=='person' and not boundary(text,m.start(),m.end(),form):
                        continue
                    ident = entry['id']; add_node(concept(ident,entry['label'],entry.get('type','expression')))
                    known.append((ident,base+m.start(),base+m.end(),entry.get('type','expression')))
        for ident,a,b,kind in known:
            if ident in definitions:
                features=[f for f in features if f[0]!=definitions[ident].get('replaces')]
                if (ident,a,b) not in features: features.append((ident,a,b))
        for ident,a,b,kind in known:
            if kind=='person' and not any(x[0]==ident for x in actors): actors.append((ident,a,b))
        for ident,a,b in actors:
            mentions.append(dict(id='mention-'+digest([did,ident,a,b])[:24],nodeId=ident,start=a,end=b))
        for ident,a,b,kind in known:
            if not any(m['nodeId']==ident and m['start']==a for m in mentions):
                mentions.append(dict(id='mention-'+digest([did,ident,a,b])[:24],nodeId=ident,start=a,end=b))
        for feature,a,b in features:
            if feature not in nodes: add_node(concept(feature))
            mentions.append(dict(id='mention-'+digest([did,feature,a,b])[:24],nodeId=feature,start=a,end=b))
        for item,a,b in clothes:
            add_node(concept(item)); garment='garment-'+digest([did,a,b])[:24]
            garment_items[garment]=item
            mentions.append(dict(id=garment,nodeId=item,start=a,end=b,garmentId=garment))
            facets=[]; comparative=bool(re.search(r'보다|비해서',text)); ambiguous=len(clothes)>1 or comparative
            # A comparison or unresolved competing garment is a mention, not a guessed edge.
            if comparative:continue
            denied=bool(re.search(r'아니(?:다|에요|었|고|라)|아닌|아닙|정정|잘못\s*(?:적|알)',text))
            relation_state='denied' if denied else 'question' if '?' in text or '？' in text else 'asserted'
            if a in compound_tees:
                compound_status='supported' if relation_state=='asserted' else 'inferred'
                claim(item,'expression:크롭티','named',garment,base,part.end(),state=relation_state,status=compound_status)
                facets.append(('expression:크롭티','related',compound_status))
            for feature,fa,fb in features:
                matched=({feature} if item in definitions[feature]['items'] else set()) if feature in definitions else (
                    (CROP_MEMBERS & set(applicable(item))) if feature==CROP else {feature} & set(applicable(item)))
                if not matched: continue
                prefix=fb<=a and not body[fb:a].strip() and not re.search(r'보다',text)
                if ambiguous and not prefix:continue
                status='supported' if relation_state=='asserted' else 'inferred'
                # A prefix of another garment must never describe this garment.
                if any(fb<=other_a<a and not body[fb:other_a].strip() for _,other_a,_ in clothes): continue
                claim(item,feature,'has_feature',garment,base,part.end(),state=relation_state,status=status,
                      sentiment=direction(body[fb:part.end()]))
                claims[-1]['dictionaryFeatureIds']=sorted(matched)
                claims[-1]['itemSpan']=(a,b)
                claims[-1]['featureSpan']=(fa,fb)
                facets.append((feature,'person_feature',status))
            for ident,ka,kb,kind in known:
                if ident in (item,*[f[0] for f in facets]) or any(x[0]==ident for x in actors):continue
                if len(clothes)!=1 or kb>a:continue
                between=body[kb:a].strip()
                if kind=='expression':
                    # An unclassified spelling next to a garment is only a mention.
                    if between not in ('라는','이라는','라고 불리는','이라고 불리는'):continue
                elif between:continue
                status='supported' if relation_state=='asserted' else 'inferred'
                relation='has_brand' if kind=='brand' else 'named'
                claim(item,ident,relation,garment,base,part.end(),state=relation_state,status=status)
                facets.append((ident,'person_brand' if kind=='brand' else 'related',status))
            for actor,pa,pb in actors:
                if len(clothes)!=1 or len(actors)!=1:continue
                state=relation_state
                if re.search(r'(?:착장|착용|옷|입은|신은).{0,15}(?:아니|잘못)|(?:정정|잘못 적|아니었)',text): state='denied'
                literal=bool(re.search(r'(?:입은|신은|착용한|입고|신고|착장.{0,5}속)',body[pb:part.end()]))
                if not literal and state=='asserted':continue
                status='supported' if len(clothes)==1 and len(actors)==1 and literal and state=='asserted' else 'inferred'
                claim(actor,item,'wears',garment,base,part.end(),state,status)
                for feature,relation,fstatus in facets:
                    claim(actor,feature,relation,garment,base,part.end(),state,
                          'supported' if status==fstatus=='supported' else 'inferred')
                key=(actor,item)
                if state=='denied' and re.search(r'정정|다시 보니',text):
                    for prior in pending.pop(key,[]): prior.update(state='retracted',status='inferred')
                elif state=='asserted':pending.setdefault(key,[]).extend(c for c in claims if c['garmentId']==garment and c['source']==actor)
        # Keep unsupported expressions as independent searchable nodes, without inventing an edge.
    unique={c['id']:c for c in claims}
    return dict(version=VERSION,nodes=list(nodes.values()),mentions=mentions,claims=list(unique.values()))
