"""Indexed, versioned graph projections; metrics count documents, never paths."""
from collections import defaultdict
from datetime import date
from discovery.store import digest
from .reader import read, concept, STATE_LABELS


class Graph:
    def __init__(self, records, periods, *, expressions=(), scope=None, keep_mentions=False):
        # Keep the declared spellings for literal projections as well as semantic reading.
        expressions = self.expressions = tuple(expressions)
        self.scope=scope or {}; self.periods=periods; self.nodes={}; self.docs={}; self.edges={}
        self.node_docs=defaultdict(set); self.edge_claims=defaultdict(list); self.claims={}
        self.document_claims=defaultdict(list)
        self.mention_spans={}
        self.windows=defaultdict(set); self.sources=set(); self.excluded=defaultdict(int)
        self.metric_cache={};self.population_cache={}
        seen=set()
        for record in records:
            period=next((p for p,w in periods.items() if w['start']<=record.get('day','')<=w['end']),None)
            if not period:continue
            text=record.get('text',''); source=record['source']
            signature=(source,' '.join(text.casefold().split()))
            if record.get('record_type') == 'review':
                # Separate shoppers or products can have identical short reviews.
                signature += ('review', record.get('product_id'), record.get('author_key'))
            if record.get('duplicate_of') or (signature in seen and (record.get('record_type') in ('post','article','review') or len(text)>=80)):
                self.excluded['reposts']+=1;continue
            if not text.strip():self.excluded['empty']+=1;continue
            seen.add(signature); d=dict(record,period=period); self.docs[d['id']]=d
            self.windows[period].add(d['id']); self.sources.add(source)
            result=read(d,expressions)
            for n in result['nodes']:
                old=self.nodes.get(n['id'])
                if not old or old['type']=='expression': self.nodes[n['id']]=n
            for m in result['mentions']:
                self.node_docs[m['nodeId']].add(d['id'])
                if keep_mentions:
                    self.mention_spans.setdefault((m['nodeId'],d['id']), (m['start'],m['end']))
            for c in result['claims']:
                self.claims[c['id']]=c
                self.document_claims[d['id']].append(c['id'])
                edge_id='edge-'+digest([c['source'],c['target'],c['type'],c['status'],c['context']['itemId']])[:24]
                self.edges.setdefault(edge_id,dict(id=edge_id,source=c['source'],target=c['target'],type=c['type'],
                    label=c['label'],status=c['status'],context=c['context']))
                self.edge_claims[edge_id].append(c['id'])
        self.version='graph-'+digest([self.scope,periods,sorted(self.docs),sorted(self.claims),sorted(self.edges),list(expressions)])[:24]
        self.adjacent=defaultdict(set)
        for edge in self.edges.values():
            self.adjacent[edge['source']].add(edge['id']);self.adjacent[edge['target']].add(edge['id'])

    def select(self, ids, period=None, source='all'):
        return {i for i in ids if i in self.docs and (not period or self.docs[i]['period']==period) and
                (source=='all' or self.docs[i]['source']==source)}

    def tally(self, ids, period, source='all'):
        ids=self.select(ids,period,source)
        cache_key=(period,source)
        if cache_key not in self.population_cache:
            pop=self.select(self.windows[period],source=source)
            denominator={(self.docs[i]['source'],self.docs[i]['author_key']) for i in pop if self.docs[i].get('author_key')}
            self.population_cache[cache_key]=(len(pop),len(denominator))
        population_count,denominator_count=self.population_cache[cache_key]
        authors={(self.docs[i]['source'],self.docs[i]['author_key']) for i in ids if self.docs[i].get('author_key')}
        roots={(self.docs[i]['source'],self.docs[i].get('root_id') or i) for i in ids}
        return dict(documents=len(ids),authors=len(authors),roots=len(roots),unknownAuthors=sum(not self.docs[i].get('author_key') for i in ids),
            denominatorAuthors=denominator_count,denominatorDocuments=population_count,authorShare=len(authors)/denominator_count if denominator_count else None)

    def metrics(self, edge, source='all'):
        cache_key=(edge['id'],source)
        if cache_key in self.metric_cache:return self.metric_cache[cache_key]
        claims=[self.claims[c] for c in self.edge_claims[edge['id']]]
        ids={c['documentId'] for c in claims};out={}
        for period in ('previous','current'):
            t=self.tally(ids,period,source)
            a=len(self.select(self.node_docs[edge['source']],period,source)); b=len(self.select(self.node_docs[edge['target']],period,source))
            t.update(sourceDocuments=a,targetDocuments=b,sourceShare=t['documents']/a if a else None,targetShare=t['documents']/b if b else None)
            out[period]=t
        a,b=out['previous'],out['current']
        comparable=self.scope.get('comparable',False)
        out['change']=dict(comparable=comparable,documentsPercent=(b['documents']/a['documents']-1)*100 if comparable and a['documents'] else None,
            authorSharePoints=(b['authorShare']-a['authorShare'])*100 if comparable and a['authorShare'] is not None and b['authorShare'] is not None else None,
            state='new' if comparable and not a['documents'] and b['documents'] else 'comparable' if comparable else 'insufficient')
        self.metric_cache[cache_key]=out
        return out

    def neighborhood(self, center, source='all', inferred=False, offset=0, limit=20, contextual=False):
        if center not in self.nodes:raise ValueError('이 범위에 없는 중심입니다.')
        ids=sorted(self.adjacent[center]);edges=[];hidden=0
        for eid in ids:
            e=self.edges[eid]
            if not any(self.docs[self.claims[c]['documentId']]['source']==source or source=='all' for c in self.edge_claims[eid]):continue
            if e['status']=='inferred' and not inferred:hidden+=1;continue
            edges.append(dict(e,metrics=self.metrics(e,source)))
        edges.sort(key=lambda e:(e['status']!='supported',-e['metrics']['current']['documents'],e['id']))
        item_edges=[]
        if contextual:
            item_edges=[e for e in edges if self.nodes[e['target'] if e['source']==center else e['source']]['type']=='item']
            edges=[e for e in edges if e not in item_edges]
        shown=edges[offset:offset+limit]; node_ids={center}|{e[k] for e in shown for k in ('source','target')}
        neighbor_edges=[]
        for e in self.edges.values():
            if contextual:break
            if center in (e['source'],e['target']) or not {e['source'],e['target']}<=node_ids:continue
            if e['status']!='supported' and not inferred:continue
            if not any(self.select([self.claims[c]['documentId']],source=source) for c in self.edge_claims[e['id']]):continue
            neighbor_edges.append(dict(e,metrics=self.metrics(e,source)))
        return dict(version=self.version,scope=self.scope,periods=self.periods,center=self.nodes[center],
            nodes=[self.nodes[k] for k in sorted(node_ids)],edges=shown,neighborEdges=neighbor_edges,total=len(edges),nextOffset=offset+len(shown) if offset+len(shown)<len(edges) else None,
            inferredCount=hidden,sources=sorted(self.sources),excluded=dict(self.excluded),
            presentation='context' if contextual else 'full',contextItems=item_edges,
            contextNodes=[self.nodes[k] for k in sorted({e[k] for e in item_edges for k in ('source','target')})],
            centerMetrics={p:self.tally(self.node_docs[center],p,source) for p in ('previous','current')},
            note='원문 서술의 연결입니다. 실제 착용, 인과적 영향이나 유행 확정을 뜻하지 않습니다.')

    def evidence(self, edge_id, source='all', period='current', offset=0, limit=10):
        if edge_id not in self.edges:raise ValueError('이 범위에 없는 관계입니다.')
        claims=[self.claims[i] for i in self.edge_claims[edge_id] if self.select([self.claims[i]['documentId']],period,source)]
        bydoc=defaultdict(list)
        for c in claims:bydoc[c['documentId']].append(c)
        ids=sorted(bydoc,key=lambda i:(self.docs[i]['day'],i),reverse=True)
        out=[]
        for ident in ids[offset:offset+limit]:
            d=self.docs[ident];cs=bydoc[ident];garments={c['garmentId'] for c in cs}
            path=[self.claims[c] for c in self.document_claims[ident] if self.claims[c]['garmentId'] in garments]
            out.append(dict(documentId=ident,source=d['source'],date=d['day'],url=d.get('url',''),text=d['text'],
                rootId=d.get('root_id'),parentText=d.get('parent_context',''),authorKnown=bool(d.get('author_key')),
                provenance=d.get('provenance','observed'),claims=cs,path=path,offsetUnit='unicode_codepoint'))
        return dict(version=self.version,edge=self.edges[edge_id],evidence=out,total=len(ids),
                    nextOffset=offset+len(out) if offset+len(out)<len(ids) else None)

    def analysis_bundle(self, center):
        # Frozen issue context always begins at the issue, independent of the UI center.
        direct=self.adjacent[center];neighbors={self.edges[e][k] for e in direct for k in ('source','target')}
        selected=set(direct)
        # Other people/products discussing the same neighboring concept are comparison branches.
        for neighbor in neighbors:
            selected.update(self.adjacent[neighbor])
        documents=set(); rows=[]; excerpts=[]
        for eid in sorted(selected):
            e=self.edges[eid];ids={self.claims[c]['documentId'] for c in self.edge_claims[eid]};documents.update(ids)
            rows.append(dict(e,metrics=self.metrics(e)))
            strata=defaultdict(list)
            for cid in self.edge_claims[eid]:
                c=self.claims[cid];d=self.docs[c['documentId']]
                strata[(d['source'],d['period'],c['state'],c['sentiment'])].append(c)
            for values in strata.values():
                for c in sorted(values,key=lambda c:c['id'])[:2]:
                    d=self.docs[c['documentId']]
                    excerpts.append(dict(id=c['id'],kind='excerpt',quote=c['quote'],start=c['start'],end=c['end'],
                        document_id=c['documentId'],source=d['source'],day=d['day'],period=d['period'],url=d.get('url',''),
                        sentiment=c['sentiment'],relation_ids=[eid],garment_id=c['garmentId'],state=c['state'],relation_status=c['status'],context=c['context']))
        documents.update(self.node_docs[center])
        return dict(version=self.version,center=self.nodes[center],scope=self.scope,periods=self.periods,
            nodeMetrics={n:{p:self.tally(self.node_docs[n],p) for p in ('previous','current')} for n in {center}|{e[k] for e in rows for k in ('source','target')}},
            nodes=[self.nodes[n] for n in sorted({center}|{e[k] for e in rows for k in ('source','target')})],
            edges=rows,documentIds=sorted(documents),evidence=list({e['id']:e for e in excerpts}.values()),
            coverage=dict(documents=len(documents),claims=sum(len(self.edge_claims[e]) for e in selected),
                          representativeExcerpts=len({e['id'] for e in excerpts})),
            note='선택 이슈의 관계와 비교 가지를 고정했다. 대표 인용은 출처·기간·서술·반응별 표본이며 전체 판독 완료를 뜻하지 않는다.')
