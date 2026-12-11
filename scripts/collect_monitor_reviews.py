"""Refresh a chronological sample of approved Eomisae fashion photo reviews."""
from collections import defaultdict
from datetime import datetime
import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, parse_qs
from monitor_collection import TEAM, Capture, arguments, load_module, save
from collect_eomisae_threads import comments

def main():
    args = arguments(__doc__, 2)
    board = load_module('review_board', TEAM/'scripts/fashion_collectors/eomisae.py')
    run = Capture('eomisae-pot', args, dict(source='eomisae', url=board.BASE,
        reason='패션 실사후기 전용 게시판. 상품·브랜드·구매 후기 필드를 제공.',
        selection='날짜별 일반 후기 중 게시물 번호가 가장 작은 고정 개수. 내용·감정·댓글 수로 선별하지 않음. 삭제 글은 대체하지 않음.',
        commentScope='공개 댓글·대댓글 전 페이지. 날짜 불명 댓글도 원장 보존. 답글의 시점·감정·속성을 원글에서 복제하지 않음.'))
    board.HERE = run.folder
    try:
        reader = board.Reader('', base='https://eomisae.co.kr')
        groups = defaultdict(dict)
        listing_pages = []
        for page in range(1, 251):
            url = board.BASE if page==1 else board.BASE+'?page='+str(page)
            raw, at = board.fetch(reader, url)
            entries = board.BeautifulSoup(raw, 'html.parser').select('.card_el.n_ntc')
            days = []
            for entry in entries:
                title = entry.select_one('h3 a[href]')
                if not title:
                    continue
                ident = re.fullmatch(r'/pot/(\d+)', title['href'])
                stamp = re.search(r'(?<!\d)(\d{2}\.\d{2}\.\d{2})(?!\d)', entry.get_text(' ', strip=True))
                if not ident or not stamp:
                    raise ValueError('후기 목록 날짜·식별자 확인 필요')
                day = datetime.strptime(stamp[1], '%y.%m.%d').date().isoformat()
                days.append(day)
                if str(args.start)<=day<=str(args.end):
                    groups[day][ident[1]] = title.get_text(' ', strip=True)
            if not days:
                raise ValueError('후기 목록 없음')
            listing_pages.append(dict(url=url, at=at, earliest=min(days), latest=max(days)))
            save(run.folder/'listed.json', dict(groups=groups, pages=listing_pages, boundaryReached=min(days)<str(args.start)))
            print('list',page,min(days),sum(map(len,groups.values())),flush=True)
            if min(days)<str(args.start):
                break
        else:
            raise ValueError('목록 경계 미확보')
        for day in run.days(args):
            audits=[]
            selected=sorted(groups[day], key=int)[:args.quota]
            for rid in selected:
                record=board.row('eomisae', rid, groups[day][rid], '', 'pot')
                try:
                    raw, at=board.fetch(reader, record['url'])
                except HTTPError as exc:
                    if exc.code not in (404,410):
                        raise
                    audits.append(dict(id=rid, status='unavailable'))
                    continue
                body=board.read_article(record,raw)
                if record['published_at'][:10]!=day or not body.strip():
                    audits.append(dict(id=rid,status='date_or_body_unconfirmed'))
                    continue
                root='eomisae:post:'+rid
                rows={root:dict(record,id=root,root_id=root,record_type='post',text=record['title']+'\n'+body,
                               provenance='observed',first_observed_at=at)}
                pages={record['url']};done=set()
                while pages-done:
                    if len(done)>=100:
                        raise ValueError('댓글 페이지 상한 도달')
                    url=min(pages-done);done.add(url)
                    page_raw,seen=(raw,at) if url==record['url'] else board.fetch(reader,url)
                    for comment in comments(page_raw,root,datetime.fromisoformat(seen)):
                        comment['url']=record['url']+'#comment_'+comment['id'].split(':')[-1]
                        rows[comment['id']]=dict(comment,record_type=comment['kind'],provenance='observed',first_observed_at=seen)
                    for anchor in board.BeautifulSoup(page_raw,'html.parser').select('a[href*="cpage="]'):
                        href=urljoin(record['url'],anchor['href']).split('#')[0]
                        parts=urlsplit(href);query=parse_qs(parts.query)
                        if (parts.scheme=='https' and parts.netloc=='eomisae.co.kr' and
                            (parts.path=='/pot/'+rid or (parts.path=='/' and query.get('mid')==['pot'] and query.get('document_srl')==[rid])) and
                            query.get('cpage',[''])[0].isdigit()):
                            pages.add(href)
                run.add(rows.values())
                undated=sum(not c.get('published_at') for c in rows.values())
                audits.append(dict(id=rid,status='public_pages_read',pages=len(done),documents=len(rows),undated=undated))
            complete=len(selected)==args.quota and all(a['status']=='public_pages_read' and not a['undated'] for a in audits)
            run.result['days'].append(dict(day=day,threads=audits,complete=complete,commentsComplete=complete,
                partialDay=day==run.scope['dataCutoff'][:10],listed=len(groups[day])))
            run.flush()
            print(day,len(audits),len(run.rows),flush=True)
        run.flush('complete')
    except Exception as exc:
        run.flush('partial' if run.rows else 'failed',exc)
        raise
    finally:
        print('CAPTURE',run.folder/'capture.json',len(run.rows),flush=True)

if __name__=='__main__':
    main()
