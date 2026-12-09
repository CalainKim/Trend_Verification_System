"""Global verified SKU ranking using the existing local multilingual E5 index."""
from collections import defaultdict
from functools import lru_cache
import gzip
import json
import re
import sqlite3
import unicodedata

from monitor_index import TEAM, use_team


def normalized(value):
    return ''.join(unicodedata.normalize('NFKC',value or '').casefold().split())


def concept_proof(claims, center, definition):
    """Honor the ontology's explicit replacement, without re-proving its definition."""
    identifiers = [center]
    replaced = definition.get('replaces')
    if isinstance(replaced, str) and replaced:
        identifiers.append(replaced)
    return next(((key, claims[key]) for key in identifiers if claims.get(key)), (None, None))


TRANSLUCENT=r'(?:은은하게\s*비치[는며]|충전재가\s*비치[는며]|반투명(?:한)?|시스루|시어\s*원단|쉬어\s*원단|sheer|translucent)'
SHELL=r'(?:겉감|외피|겉\s*원단|outer\s*(?:shell|fabric))'
SHELL_PROOF=re.compile(fr'(?:{TRANSLUCENT}\s*(?:시어쉘\s*)?{SHELL}|{SHELL}(?:[은는이가]\s*|\s*[:/·-]\s*){TRANSLUCENT})',re.I)


@lru_cache(maxsize=1)
def sheer_proofs(path,mtime):
    verified={}
    with gzip.open(path,'rt',encoding='utf8') as stream:
        for row in map(json.loads,stream):
            if row.get('status')!='confirmed': continue
            matches=[]
            for c in row.get('claims',[]):
                q=c.get('quote') or ''
                if c.get('value')=='detail.sheer_shell' or (c.get('value')=='detail.see_through' and c.get('part') in ('겉감','외피','outer_shell')):
                    matches.append(q)
            # A literal specification can be present in a retailer title or a reviewed phrase.
            # Ignore bare product/market names and negated transparency.
            for t in [row.get('name',''),*(c.get('quote') or '' for c in row.get('claims',[]))]:
                m=SHELL_PROOF.search(t)
                if m and not re.search(r'(?:않|아니|없|없는|없이|방지|차단|아님)',t[max(0,m.start()-8):m.end()+12]):
                    matches.append(m.group())
            if any(matches): verified[row['platform']+'/'+str(row['product_id'])]=next(q for q in matches if q)
    return verified


@lru_cache(maxsize=2)
def brand_index(path,mtime):
    result=defaultdict(dict)
    with gzip.open(path,'rt',encoding='utf8') as stream:
        for row in map(json.loads,stream):
            if row.get('status')!='confirmed' or not row.get('item'): continue
            sku=row['platform']+'/'+str(row['product_id'])
            for brand in (row.get('brand_kor'),row.get('brand_eng')):
                if brand: result[normalized(brand)][sku]=brand
    return result


def diverse(rows,required,limit=5):
    """Keep rank one. Diversify secondary feature sets inside the high-similarity pool."""
    ordered=sorted(rows,key=lambda r:(-r['score'],r['sku']))
    if not ordered: return []
    # Keep ties at the fortieth score. Avoid long runs of otherwise identical variant SKUs.
    cutoff=max(ordered[min(39,len(ordered)-1)]['score'],ordered[0]['score']-0.04)
    pool=[r for r in ordered if r['score']>=cutoff]
    selected=[pool.pop(0)]
    def features(r): return set(r['secondary'])-{required}
    while pool and len(selected)<limit:
        def adjusted(row):
            values=features(row)
            def similarity(picked):
                other=features(picked)
                return len(values & other)/len(values | other) if values or other else 1.
            overlap=max(similarity(p) for p in selected)
            return (-(row['score']-0.025*overlap),-row['score'],row['sku'])
        index=min(range(len(pool)),key=lambda i:adjusted(pool[i]))
        selected.append(pool.pop(index))
    # If there are fewer than five near ties, consider the next eligible results in relevance order.
    used={r['sku'] for r in selected}
    for r in ordered:
        if len(selected)>=limit: break
        if r['sku'] not in used:
            selected.append(r)
            used.add(r['sku'])
    return selected


def match(center,label,conditions):
    use_team(TEAM)
    from reaction_demo import shop
    from common import CATALOG, EXPORT, ITEMS, VOCAB, feature_name
    items={c['item']:c for c in conditions if c['item'] in ITEMS}
    base=dict(products=[],productGroups=[],productStatus='empty',productLabel='',productReason='')
    if not items:
        return {**base,'productStatus':'unsupported_scope','productReason':'근거가 확인된 품목이 현재 상의·아우터·바지 색인 범위에 없습니다.'}
    from theme_corpus.expand_20261208 import SEEDS
    definition=next((s for s in SEEDS if s['id']==center),None) or VOCAB.get(center,{})
    terms=[label,definition.get('definition',''),*definition.get('forms',definition.get('aliases',[]))[:5]]
    brands=sheer=None
    if center.startswith('brand:'):
        path=EXPORT/'products.jsonl.gz'
        brands=brand_index(path,path.stat().st_mtime_ns).get(normalized(label),{})
    if center=='detail.sheer_shell':
        path=EXPORT/'products.jsonl.gz'
        sheer=sheer_proofs(path,path.stat().st_mtime_ns)
    matched=[]
    with sqlite3.connect(CATALOG.as_uri()+'?mode=ro',uri=True) as db:
        model=db.execute('SELECT name,revision FROM model').fetchone()
        if model!=(shop.DEFAULT_MODEL,shop.REVISION):
            raise RuntimeError('상품 색인의 E5 모델 버전이 다릅니다.')
        slots=','.join('?' for _ in items)
        count=0
        for sku,name,item,encoded,desc in db.execute(f'SELECT sku,name,item,claims,description FROM products WHERE item IN ({slots})',tuple(items)):
            count+=1
            claims=json.loads(encoded)
            source_concept,proof=concept_proof(claims,center,definition)
            if brands is not None: source_concept,proof=center,brands.get(sku)
            if not proof and sheer is not None: proof=sheer.get(sku)
            if not proof: continue
            optional=[f for f in items[item].get('features',[]) if f in claims and f!=center]
            features=[dict(id=center,label=label,quote=proof,required=True,sourceConcept=source_concept or center)]
            features.extend(dict(id=f,label=feature_name(f),quote=claims[f],required=False) for f in optional if f in VOCAB)
            matched.append(dict(sku=sku,name=name,item=item,itemLabel=ITEMS[item],quote=proof,matchedFeatures=features,
                                brand=proof if brands is not None else None,
                                reason=f"{label} 이슈에서 확인한 {ITEMS[item]} 품목에 해당하며 상품 정보에서 선택 조건을 확인했습니다.",
                                secondary=sorted(k for k in claims if k!=center and k in VOCAB and VOCAB[k]['axis'] not in ('item','market_name')),
                                description=desc,conditionEvidence=items[item].get('evidence',[]),
                                featureEvidence={f:items[item].get('featureEvidence',{}).get(f) for f in optional}))
        query=' '.join(dict.fromkeys(t for t in [*terms,*[ITEMS[i] for i in items],
                    *(feature_name(f) for c in items.values() for f in c.get('features',[]) if f in VOCAB)] if t))
        base.update(query=query,model=model[0],modelRevision=model[1],eligibleProducts=len(matched),scopeProducts=count)
        if not matched:
            return {**base,'productStatus':'missing_product_evidence' if count else 'unindexed_item',
                    'productReason':'이 품목의 내부 상품 정보에서 선택한 브랜드·속성을 확인할 수 없습니다.' if count else '확인된 품목의 상품이 현재 색인에 없습니다.'}
        np,_,_=shop.encoder()
        needed={p['description'] for p in matched}
        vectors=[(i,v) for i,v in db.execute('SELECT id,vector FROM descriptions ORDER BY id') if i in needed]
        if len(vectors)!=len(needed) or any(not isinstance(v,bytes) or len(v)!=4*shop.EMBED_DIM for _,v in vectors):
            raise RuntimeError('일부 상품의 색인 벡터가 없습니다.')
        matrix=np.frombuffer(b''.join(v for _,v in vectors),dtype='float32').reshape(-1,shop.EMBED_DIM)
        if not np.isfinite(matrix).all() or not np.allclose(np.linalg.norm(matrix,axis=1),1.,atol=.005):
            raise RuntimeError('상품 벡터가 정규화되지 않았습니다.')
        scores={i:float(score) for (i,_),score in zip(vectors,matrix@shop.encode([query],'query: ')[0])}
    for row in matched: row['score']=scores[row.pop('description')]
    groups=defaultdict(list)
    for row in sorted(matched,key=lambda r:(-r['score'],r['sku'])): groups[row['item']].append(row)
    def card(row): return {k:v for k,v in row.items() if k!='secondary'}
    return {**base,'productStatus':'matched','products':[card(r) for r in diverse(matched,center)],
            '_groupRows':{k:[card(r) for r in v] for k,v in groups.items()},
            'productGroups':[dict(item=k,label=ITEMS[k],count=len(v),products=[card(r) for r in v[:10]])
                             for k,v in sorted(groups.items())]}
