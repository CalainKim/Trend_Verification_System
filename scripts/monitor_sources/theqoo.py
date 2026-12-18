"""Public chronological /fashion sample, using the exact site-provided comment widget."""
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request
import gzip
import json
import re
import sys
import time

HERE=Path(__file__).resolve().parent
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'fashion_observations/sns_pilot'))
from bs4 import BeautifulSoup
from community_originals import Reader,KST,UA

HOST='https://theqoo.net'
BOARD=HOST+'/fashion'
BEGIN,END=date(2026,11,17),date(2026,12,7)
QUOTA=2
RULE='더쿠 패션 게시판의 각 게시일 일반글을 게시 순번이 낮은 순으로 확인해 공개 글 2개를 선정했다. 공지·광고를 제외하고 내용·인기·댓글 수로 고르지 않았다. 비교에는 게시 후 6시간 동안의 공개 댓글과 지목 답글을 포함한다.'
NOW=lambda:datetime.now(KST)


def save(path,obj):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    temp.replace(path)


def request(r,path,widget=None):
    if not (path=='/fashion' or re.fullmatch(r'/fashion\?page=\d+',path) or re.fullmatch(r'/fashion/\d+',path)
            or path=='/index.php' and widget):
        raise ValueError('Outside approved fashion path')
    url=HOST+path
    if not r.allowed(url):raise ValueError('Robots disallows '+url)
    body=None if widget is None else urlencode(dict(act='dispTheqooContentCommentListTheqoo',document_srl=widget[0],cpage=widget[1])).encode()
    rawdir=HERE/'raw';rawdir.mkdir(exist_ok=True)
    key=sha256(url.encode()+(body or b'')).hexdigest()[:24]
    cached,meta=rawdir/(key+'.gz'),rawdir/(key+'.json')
    if cached.exists() and meta.exists():
        return gzip.decompress(cached.read_bytes()),json.loads(meta.read_text(encoding='utf8'))['at']
    if body is None:
        raw=r.get(url)
    else:
        time.sleep(max(0,r.delay-(time.monotonic()-r.last)))
        try:
            req=Request(url,body,headers={'User-Agent':UA,'Content-Type':'application/json; charset=utf-8',
                'Referer':BOARD+'/'+widget[0],'Accept':'application/json','X-Requested-With':'XMLHttpRequest'})
            with r.opener.open(req,timeout=18) as response:raw=response.read()
        finally:r.last=time.monotonic()
    at=NOW().isoformat(timespec='seconds')
    if not raw.strip() or b'cf-chl-' in raw[:4000]:raise ValueError('Empty response or access challenge')
    cached.write_bytes(gzip.compress(raw))
    save(meta,dict(url=url,method='GET' if body is None else 'POST',widget=widget,at=at,bytes=len(raw),sha256=sha256(raw).hexdigest()))
    return raw,at


def list_day(text,at):
    observed=datetime.fromisoformat(at).date()
    if re.fullmatch(r'\d\d:\d\d',text):return observed
    if re.fullmatch(r'\d\d\.\d\d',text):
        month,day=map(int,text.split('.'))
        result=date(observed.year,month,day)
        return result if result<=observed else result.replace(year=result.year-1)
    return datetime.strptime(text,'%y.%m.%d').date()


def list_roots(r):
    cache=HERE/'listed.json'
    if cache.exists():return json.loads(cache.read_text(encoding='utf8'))['roots']
    roots={}; old_min=None
    for page in range(1,301):
        raw,at=request(r,'/fashion' if page==1 else '/fashion?page='+str(page))
        s=BeautifulSoup(raw,'html.parser');days=[]; ordinals=[]
        for tr in s.select('tbody tr'):
            num=tr.select_one('td.no');a=tr.select_one('td.title a[href]')
            if not num or not num.get_text(strip=True).isdigit():continue
            if not a or not (match:=re.fullmatch(r'/fashion/(\d+)(?:\?page=\d+)?',a['href'])):raise ValueError('Unrecognised general list row')
            rid=match[1]; ordinal=int(num.get_text(strip=True))
            day=list_day(tr.select_one('td.time').get_text(strip=True),at)
            days.append(day);ordinals.append(ordinal)
            if BEGIN<=day<=END:roots[rid]=[day.isoformat(),ordinal]
        if not days or days!=sorted(days,reverse=True) or old_min is not None and max(days)>old_min:
            raise ValueError('Invalid chronological page '+str(page))
        if ordinals!=sorted(ordinals,reverse=True):raise ValueError('Nonchronological list ordering')
        old_min=min(days)
        print('list',page,min(days),len(roots),flush=True)
        if old_min<BEGIN:
            save(cache,dict(roots=roots,pages=page,olderBoundary=str(old_min),collectedAt=at))
            return roots
    raise ValueError('List cap reached before boundary')


def thread(r,rid,day):
    raw,seen=request(r,'/fashion/'+rid);s=BeautifulSoup(raw,'html.parser')
    body=s.select_one('.rd_body article .xe_content,.rd_body .xe_content')
    title=s.select_one('meta[property="og:title"]')
    title=title.get('content','') if title else (s.title.get_text(' ',strip=True) if s.title else '')
    title=title.removeprefix('더쿠 - ').strip()
    stamp=next((n.get_text(strip=True) for n in s.select('.side.fr span')
                if re.fullmatch(r'\d{4}\.\d\d\.\d\d\s+\d\d:\d\d',n.get_text(strip=True))),None)
    if body is None or not stamp or not title:raise ValueError('Article unavailable or different markup '+rid)
    root_dt=datetime.strptime(stamp,'%Y.%m.%d %H:%M').replace(tzinfo=KST)
    if str(root_dt.date())!=day:raise ValueError('Listing/absolute article date mismatch '+rid)
    root='theqoo:fashion:post:'+rid;url=BOARD+'/'+rid
    shared=dict(source='theqoo_fashion',provenance='observed',root_id=root,url=url)
    text=body.get_text('\n',strip=True)
    rootrow=dict(shared,id=root,record_id=root,record_type='post',author_key=None,author_status='anonymous_unresolved',
                 parent_id=None,title=title,text=title+ ('\n'+text if text else ''),published_at=root_dt.isoformat(),
                 timestamp_precision='minute',first_observed_at=seen)
    marker=s.select_one('.comment_header_bar b')
    widget=s.select_one('.fdb_lst_wrp')
    if not marker or not widget or not re.search(r'loadReply\(\s*'+rid+r'\s*,\s*0',str(widget)):
        raise ValueError('Public comment widget/count unavailable '+rid)
    advertised=int(marker.get_text(strip=True).replace(',','')); page=0; ordered={}; requested=set()
    while page not in requested and len(requested)<100:
        requested.add(page)
        raw,at=request(r,'/index.php',(rid,page))
        result=json.loads(raw)
        if str(result.get('document_srl'))!=rid or 'comment_list' not in result or 'now_comment_page' not in result:
            raise ValueError('Unexpected public comment result '+rid)
        comments=result.get('comment_list') or []
        vals=comments.values() if isinstance(comments,dict) else comments
        for comment in vals:
            cid=str(comment['srl'])
            ordered[cid]=(comment,at)
        current=int(result['now_comment_page'] or 0)
        if current<=1:break
        page=current-1
    else:raise ValueError('Comment pagination incomplete '+rid)
    rows=[rootrow];missing=Counter()
    if len(ordered)!=advertised:missing['commentCountMismatch']+=1
    for cid,(comment,at) in ordered.items():
        value=BeautifulSoup(str(comment.get('ct') or ''),'html.parser').get_text(' ',strip=True)
        rawdate=str(comment.get('rd') or '')
        if not re.fullmatch(r'\d{14}',rawdate):missing['undated']+=1;continue
        dt=datetime.strptime(rawdate,'%Y%m%d%H%M%S').replace(tzinfo=KST)
        if not value:missing['mediaOnlyOrDeleted']+=1;continue
        if value.strip() in ('삭제된 댓글입니다.','삭제된 댓글입니다','삭제된 댓글','삭제된 글입니다.','삭제된 글'):
            missing['mediaOnlyOrDeleted']+=1;continue
        if root_dt+timedelta(hours=6)<dt<root_dt+timedelta(hours=6,minutes=1):missing['timingBoundary']+=1
        ident='theqoo:fashion:comment:'+cid
        rows.append(dict(shared,id=ident,record_id=ident,record_type='comment',author_key=None,
            author_status='anonymous_unresolved',parent_id=root,replyReferences=re.findall(r'@(\d+)',value),
            parent_relation='flat_public_comments',text=value,published_at=dt.isoformat(),timestamp_precision='second',
            first_observed_at=at))
    checked=min(datetime.fromisoformat(x[1]) for x in ordered.values()) if ordered else datetime.fromisoformat(at)
    if checked<root_dt+timedelta(hours=6,minutes=1):missing['unmatured']+=1
    for doc in rows:
        if doc['record_type']=='post':doc['followupCheckedAt']=checked.isoformat()
    return rows,missing,dict(rootId=root,advertised=advertised,visibleIds=len(ordered),pages=len(requested),followupCheckedAt=checked.isoformat())


def run():
    manifest=dict(schemaVersion=1,source='theqoo_fashion',sourceLabel='더쿠 패션',scopeUrl=BOARD,
        fashionScope=dict(approved=True,url=BOARD,reason='공식 패션 전용 카테고리의 코디·구매 질문과 착용 후기',checkedAt=NOW().isoformat()),
        selectionRule=RULE,rootsPerDay=QUOTA,followupHours=6,dataThrough=str(END),days=[],documents=[])
    save(HERE/'scope.json',{k:v for k,v in manifest.items() if k not in ('days','documents')})
    reader=Reader('',base=HOST);roots=list_roots(reader)
    groups=defaultdict(list)
    for rid,(day,num) in sorted(roots.items(),key=lambda pair:pair[1][1]):groups[day].append(rid)
    days=[BEGIN+timedelta(days=n) for n in range(1+(END-BEGIN).days)]
    days.sort(key=lambda x:(x<END-timedelta(days=13),x))
    for day in days:
        key=str(day); chosen=[]; missing=Counter(); checks=[]
        for rid in groups[key]:
            try:rows,issues,audit=thread(reader,rid,key)
            except HTTPError as ex:
                if ex.code not in (404,410):raise
                missing['unavailable']+=1;continue
            chosen.append(rows[0]['id']);manifest['documents'].extend(rows);missing.update(issues);checks.append(audit)
            if len(chosen)==QUOTA:break
        complete=len(chosen)==QUOTA and not any(missing[s] for s in ('undated','commentCountMismatch','timingBoundary','unmatured'))
        manifest['days'].append(dict(day=key,selectedRootIds=chosen,complete=complete,commentsComplete=complete,
            followupCheckedAt=min((c['followupCheckedAt'] for c in checks),default=None),
            missing=dict(missing),threads=checks))
        manifest['collectedAt']=NOW().isoformat()
        save(HERE/'progress.json',manifest)
        print('day',key,complete,'roots',len(chosen),'records',len(manifest['documents']),dict(missing),flush=True)
    manifest['days'].sort(key=lambda row:row['day'])
    save(HERE/'candidate-panel.json',manifest)


if __name__=='__main__':
    run()
