"""Archive public articles from the actual Allure style section."""
from datetime import datetime
from hashlib import sha256
import gzip
import re
from urllib.parse import urlsplit
from monitor_collection import Capture, arguments, save, now, KST
from community_originals import Reader
from bs4 import BeautifulSoup

HOST='https://www.allurekorea.com'
BOARD=HOST+'/style/'

def main():
    args=arguments(__doc__,20)
    run=Capture('allure-style',args,dict(source='allure_style',url=BOARD,
        reason='얼루어 사이트의 스타일 섹션. 각 기사 article:section도 패션 범주인지 확인.',
        selection=f'스타일 첫 목록에서 기간 안의 기사 최대 {args.quota}건을 게시 순으로 확인. 키워드·감정으로 고르지 않음. 목록 경계가 없으므로 전체 기간 비교 분모로 사용하지 않음.',
        commentScope='기사의 공개 댓글 제공 여부 확인. 댓글 UI가 없는 기사는 미제공으로 기록하며 댓글 0개의 근거로 삼지 않음.'))
    run.scope.update(samplingMode='chronological_bounded',comparisonEligible=False,rootsPerDay=None,articleLimit=args.quota)
    save(run.folder/'scope.json',run.scope)
    try:
        reader=Reader('',base=HOST)
        def get(url):
            raw=reader.get(url);at=now();key=sha256(url.encode()).hexdigest()[:24]
            rawdir=run.folder/'raw';rawdir.mkdir(exist_ok=True)
            (rawdir/(key+'.html.gz')).write_bytes(gzip.compress(raw))
            save(rawdir/(key+'.json'),dict(url=url,at=at,sha256=sha256(raw).hexdigest(),bytes=len(raw)))
            return raw,at
        raw,at=get(BOARD)
        listing=BeautifulSoup(raw,'html.parser');links={}
        for anchor in listing.select('a[href]'):
            url=anchor['href'];parts=urlsplit(url)
            match=re.match(r'/(\d{4})/(\d{2})/(\d{2})/',parts.path)
            if parts.netloc!=urlsplit(HOST).netloc or not match:
                continue
            day='-'.join(match.groups())
            if str(args.start)<=day<=str(args.end):
                links.setdefault(url,dict(day=day,title=anchor.get_text(' ',strip=True)))
        save(run.folder/'listed.json',dict(url=BOARD,at=at,links=links,boundaryReached=False))
        checks=[]
        for url,item in sorted(links.items(),key=lambda x:x[1]['day'],reverse=True)[:args.quota]:
            raw,at=get(url);soup=BeautifulSoup(raw,'html.parser')
            def meta(key):
                node=soup.select_one('meta[property="'+key+'"]')
                return node.get('content','') if node else ''
            stamp=meta('article:published_time');section=meta('article:section')
            body=soup.select_one('.post_content.common_content')
            if not stamp or body is None or section not in {'STYLE','STYLING','SHOPPING','TREND'}:
                checks.append(dict(url=url,status='section_date_or_body_unconfirmed'));continue
            published=datetime.fromisoformat(stamp.replace('Z','+00:00')).astimezone(KST)
            if not str(args.start)<=str(published.date())<=str(args.end) or published>datetime.fromisoformat(at):
                checks.append(dict(url=url,status='outside_period'));continue
            for node in body.select('script,style,iframe,.related,.post_widget'):
                node.decompose()
            title=meta('og:title');text=body.get_text('\n',strip=True)
            ident='allure:'+sha256(url.encode()).hexdigest()[:20]
            comments_ui=bool(soup.select('#comments,.comment-list,.commentlist,form#commentform'))
            run.add([dict(source='allure_style',id=ident,record_id=ident,root_id=ident,parent_id=None,
                url=url,sectionUrl=BOARD,section=section,record_type='article',title=title,text=title+'\n'+text,
                published_at=published.isoformat(),timestamp_raw=stamp,timestamp_precision='second',
                first_observed_at=at,author_key=meta('article:author') or None,
                comment_status='public_widget_uncollected' if comments_ui else 'not_exposed')])
            checks.append(dict(url=url,status='article_captured',comments='uncollected' if comments_ui else 'not_exposed'))
            run.result['articles']=checks;run.flush()
            print(item['day'],title,len(text),flush=True)
        run.flush('complete')
    except Exception as exc:
        run.flush('partial' if run.rows else 'failed',exc)
        raise
    finally:
        print('CAPTURE',run.folder/'capture.json',len(run.rows),flush=True)

if __name__=='__main__':
    main()
