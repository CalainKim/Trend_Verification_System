"""Read the dated tag corpus and compare literal search, ontology links and reactions."""
import csv
import hashlib
import heapq
import json
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache

from common import ITEMS, SCOPES, STUDY, VOCAB, features, in_scope
from history import days, parse_window
from mentions import buckets

SOURCES=("observed","synthetic","synthetic_sample","demo")

@lru_cache(maxsize=1)
def manifest():
    data=json.loads((STUDY/"태그반응_집계.json").read_text(encoding="utf8"))
    data["archivedGroups"]=json.loads(json.dumps(data["groups"]))
    data["archivedTotal"]=data["total"]
    rows=[r for batch in index("observed").values() for r in batch]
    data["groups"]["observed"].update(documents=len(rows),sources=dict(Counter(r["source"] for r in rows)))
    data["total"]=sum(g["documents"] for g in data["groups"].values())
    data["qualityPolicy"]="exclude-disclosed-commercial-v1"
    return data

@lru_cache(maxsize=4)
def index(source):
    data=defaultdict(list)
    if source=="observed":
        from quality_gate import exclude
        rows=[r for batch in index("observed_all").values() for r in batch]
        for row in exclude(rows)[0]:
            row={**row,"sampling_track":"exploration"}
            data[date.fromisoformat(row["day"])].append(row)
    elif source=="combined":
        for group in ("observed","synthetic"):
            for day,rows in index(group).items():data[day].extend(rows)
    elif source=="synthetic_sample":
        rows=(r for day in index("synthetic").values() for r in day)
        for row in heapq.nsmallest(15000,rows,key=lambda r:hashlib.sha256(r["record_id"].encode()).digest()):
            data[date.fromisoformat(row["day"])].append(row)
    else:
        with (STUDY/"태그반응_100000.csv").open(encoding="utf-8-sig",newline="") as stream:
            for row in csv.DictReader(stream):
                if row["provenance"]!=("observed" if source=="observed_all" else source):continue
                row["hits"]=json.loads(row.pop("tags_json"))
                data[date.fromisoformat(row["day"])].append(row)
    return data

def reaction_profile(evidence,key):
    counts=Counter(positive=0,negative=0,mention=0,review=0)
    authors=set()
    origins=Counter()
    spellings=Counter()
    provenance=Counter()
    exact=0
    examples=[]
    label=VOCAB[key]["label"] if key else ""
    for row,hits in evidence:
        kinds={h["sentiment"] for h in hits} - {"mention"}
        counts.update(kinds or {"mention"})
        src=row["source"].removesuffix("_comment")
        if row.get("author_key"):authors.add((src,row["author_key"]))
        origins[src,row["origin_id"]]+=1
        provenance[row["provenance"]]+=1
        spellings.update(set(h["term"] for h in hits))
        if label in row["text"]:exact+=1
        elif len(examples)<3 and hits[0]["term"] not in {e["term"] for e in examples}:
            examples.append(dict(term=hits[0]["term"],quote=hits[0]["quote"],url=row["url"],source=row["source"]))
    return dict(counts=dict(counts),total=sum(counts.values()),documents=len(evidence),
                authors=len(authors),origins=len(origins),largestOrigin=max(origins.values(),default=0),
                literal=exact,additional=len(evidence)-exact,label=label,aliases=sorted(spellings.items(),key=lambda v:(-v[1],v[0]))[:6],
                examples=examples,provenance=dict(provenance))

def analyze(start,end,scope,source,unit="day",selected="",bucket_start="",offset=0,sentiment=""):
    if (scope!="all" and scope not in SCOPES) or source not in SOURCES or unit not in ("day","week","month") or offset<0:
        raise ValueError("품목, 자료, 집계 단위를 확인하세요.")
    if sentiment not in ("","positive","negative","mention","review"):raise ValueError("반응 분류를 확인하세요.")
    if selected and (selected not in VOCAB or (scope!="all" and selected not in features(scope) and not (selected in ITEMS and in_scope(selected,scope)))):
        raise ValueError("품목에 적용되는 태그를 선택하세요.")
    start,end=parse_window(start,end)
    if end.isoformat()>max(v["range"][1] for v in manifest()["groups"].values()):
        raise ValueError("수집 종료일까지 조회할 수 있습니다.")
    periods=buckets(start,end,unit)
    if bucket_start and (not selected or bucket_start not in {b["start"] for b in periods}):
        raise ValueError("선택한 기간의 점을 선택하세요.")
    import model_readings
    original_records, model_coverage = model_readings.snapshot(source,start,end)
    records={d:[r for r in rs if r["reading"]["status"]=="complete"] for d,rs in original_records.items()}
    bucket_of={}
    for i,b in enumerate(periods):
        dates=days(date.fromisoformat(b["start"]),date.fromisoformat(b["end"]))
        b["coveredDays"]=sum(bool(records.get(d)) for d in dates)
        b["partial"]=b["coveredDays"]<b["days"]
        b["pending"]=sum(1 for d in dates for r in original_records.get(d,()) if r["reading"]["status"]!="complete")
        b["partial"]=b["partial"] or bool(b["pending"])
        bucket_of.update(dict.fromkeys(dates,i))
    documents=0
    counts=defaultdict(Counter)
    tagged=defaultdict(list)
    for day,i in bucket_of.items():
        for row in records.get(day,()):
            found=defaultdict(list)
            for h in row["hits"]:
                if scope=="all" or in_scope(h["item_id"],scope):
                    found[h["feature_id"]].append(h)
            if found:documents+=1
            for key,hits in found.items():
                counts[key][i]+=1
                tagged[key].append((row,hits))
    ranking=[dict(id=k,label=VOCAB[k]["label"],count=sum(freq.values()),
                  series=[dict(count=freq[i] if b["coveredDays"] else None) for i,b in enumerate(periods)])
             for k,freq in counts.items()]
    ranking.sort(key=lambda r:(-r["count"],r["label"],r["id"]))
    selected=selected if selected in counts else (next((r["id"] for r in ranking if r["id"] not in ITEMS),ranking[0]["id"]) if ranking and not selected else "")
    all_evidence=tagged.get(selected,[])
    focus=next((b for b in periods if b["start"]==bucket_start),None)
    authors=[(set(),set()) for _ in periods]
    for row,hits in all_evidence:
        a,p=authors[bucket_of[date.fromisoformat(row["day"])]]
        who=row["source"].removesuffix("_comment"),row["author_key"]
        if row.get("author_key"):a.add(who)
        if row.get("author_key") and any(h["sentiment"]=="positive" for h in hits):p.add(who)
    series=[dict(all=len(a),positive=len(p)) if b["coveredDays"] else None for (a,p),b in zip(authors,periods)]
    evidence=[e for e in all_evidence if not focus or focus["start"]<=e[0]["day"]<=focus["end"]]
    evidence.sort(key=lambda e:(e[0]["day"],e[0]["published_at"],e[0]["source"],e[0]["record_id"]),reverse=True)
    profile=reaction_profile(evidence,selected)
    if sentiment:
        evidence=[(r,[h for h in hs if h["sentiment"]==sentiment]) for r,hs in evidence
                  if sentiment in ({h["sentiment"] for h in hs}-{"mention"} or {"mention"})]
    page=[]
    for row,hits in evidence[offset:offset+40]:
        opinions={}
        for h in hits:opinions.setdefault(h["sentiment"],h)
        if len(opinions)>1:opinions.pop("mention",None)
        visible=list(opinions.values())
        page.append({**{k:row[k] for k in ("day","source","record_id","url","text","provenance","reading")},
                     "parentContext":row.get("parent_context", ""), "recordType":row.get("record_type", "post"),
                     **visible[0],"opinions":visible})
    return dict(start=str(start),end=str(end),unit=unit,scope=scope,source=source,documents=documents,
                coveredDays=sum(b["coveredDays"] for b in periods),length=len(bucket_of),buckets=periods,
                ranking=ranking,selected=selected,bucketStart=bucket_start,terms=[v[0] for v in profile["aliases"][:5]],
                evidenceCount=len(evidence),evidence=page,profile=profile,authorSeries=series,sentiment=sentiment,modelCoverage=model_coverage)
