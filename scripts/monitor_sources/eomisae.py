"""Census of public list pages, with a two-root daily fashion-review sample."""
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin,urlsplit

HERE=Path(__file__).resolve().parent
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'fashion_observations/sns_pilot')]
from bs4 import BeautifulSoup
from community_originals import Reader,KST,row,read_article

BASE='https://eomisae.co.kr/pot'
START,END=date(2026,11,17),date(2026,12,7)
DATE=re.compile(r'(?<!\d)(26\.\d{2}\.\d{2})(?!\d)')
RULE='어미새 패션후기(/pot) 일반글 중 일별 최초 공개 글 2개를 게시물 번호순으로 선정했다. 공지와 광고를 제외하고 글 내용·반응과 무관하게 선정했다. 비교는 원글 게시 뒤 6시간 동안의 공개 댓글·대댓글을 사용한다.'


def now():
    return datetime.now(KST).isoformat(timespec='seconds')


def save(name,obj):
    target=HERE/name
    temp=target.with_suffix('.tmp')
    temp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    temp.replace(target)


def fetch(reader,url):
    # Cache both original bytes and capture timestamp; a lost request cannot
    # silently become a zero-comment thread. Stop on challenge or access denial.
    domain=urlsplit(url)
    if domain.netloc!='eomisae.co.kr' or not (domain.path=='/pot' or re.fullmatch(r'/pot/\d+',domain.path)
            or domain.path=='/' and 'mid=pot' in domain.query):
        raise ValueError('Outside approved board')
    rawdir=HERE/'raw';rawdir.mkdir(exist_ok=True)
    key=sha256(url.encode()).hexdigest()[:24]
    path=rawdir/(key+'.html.gz'); meta=rawdir/(key+'.json')
    if path.exists() and meta.exists():
        return gzip.decompress(path.read_bytes()),json.loads(meta.read_text(encoding='utf8'))['at']
    if not reader.allowed(url):
        raise ValueError('robots disallows '+url)
    raw=reader.get(url); at=now()
    if not raw.strip() or b'cf-chl-' in raw[:4000]:
        raise ValueError('Empty response or challenge: '+url)
    path.write_bytes(gzip.compress(raw))
    meta.write_text(json.dumps(dict(url=url,at=at,bytes=len(raw),sha256=sha256(raw).hexdigest())),encoding='utf8')
    return raw,at


def list_roots(reader):
    result={}
    prev=None
    for page in range(1,251):
        url=BASE if page==1 else BASE+'?page='+str(page)
        raw,at=fetch(reader,url)
        soup=BeautifulSoup(raw,'html.parser')
        dates=[]
        for a in soup.select('a[href]'):
            m=re.fullmatch(r'/pot/(\d+)',a['href'])
            if not m or a.get_text(strip=True)!='Read More':
                continue
            ident=m[1]
            block=a
            for ancestor in a.parents:
                ids={q['href'] for q in ancestor.select('a[href]') if re.fullmatch(r'/pot/\d+',q['href'])}
                if ids!={a['href']}:
                    break
                label=DATE.search(ancestor.get_text(' ',strip=True))
                if label:
                    block=ancestor
                    break
            label=DATE.search(block.get_text(' ',strip=True))
            if not label:
                raise ValueError('Missing item-level listing date '+ident)
            day=datetime.strptime(label[1],'%y.%m.%d').date()
            dates.append(day)
            if START<=day<=END:
                result[ident]=day.isoformat()
        if not dates or dates!=sorted(dates,reverse=True) or (prev and max(dates)>prev):
            raise ValueError('List is empty or not chronological on page '+str(page))
        prev=min(dates)
        print('list',page,str(min(dates)),str(max(dates)),len(result),flush=True)
        if min(dates)<START:
            save('listed.json',dict(roots=result,pages=page,through=at,start=str(START),end=str(END)))
            return result
    raise ValueError('Listing cap before boundary')


if __name__=='__main__':
    save('scope.json',dict(scopeUrl=BASE,source='eomisae_pot',sourceLabel='어미새 패션후기',
         checkedAt=now(),evidence='사이트 내 실사후기/패션후기 게시판이며 원글에 브랜드·상품명·사이즈와 구매 후기가 게시된다.',
         selectionRule=RULE,rootsPerDay=2,followupHours=6,start=str(START),end=str(END)))
    list_roots(Reader('eomisae'))
