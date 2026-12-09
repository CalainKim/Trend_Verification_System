"""Collect explicitly labelled issue discovery from the approved mf fashion board."""
from datetime import datetime
from urllib.parse import urlencode
from monitor_collection import Capture, arguments, save
import collect_published_fashion_panel as panel

def main():
    args=arguments(__doc__, 12, search_terms=['살로몬','시어쉘'])
    run=Capture('dcinside-mf-issue', args, dict(source='dcinside',url=panel.BOARD,
        reason='남자패션 전용 게시판 안의 제품·의류 논의만 확인.',
        selection=f"같은 게시판의 공개 제목·본문 검색: {', '.join(args.terms)}. 검색어별 첫 3페이지, 기간 안의 최근 고유 원글 최대 {args.quota}건. 감정으로 선택하지 않음.",
        commentScope='선정 원글의 모든 공개 댓글·대댓글. 탐색 표본으로 기본 기간 비교 분모에서 제외.'))
    run.scope.update(samplingMode='exploration', comparisonEligible=False, searchTerms=args.terms, rootsPerDay=None, postLimit=args.quota)
    save(run.folder/'scope.json',run.scope)
    run.flush()
    try:
        archive=panel.dc.Archive(run.folder)
        archive.db.execute('CREATE TABLE IF NOT EXISTS verified_threads(id TEXT PRIMARY KEY,count INTEGER,payload TEXT)')
        client=panel.dc.Client(archive,2)
        roots={};pages=[]
        for term in run.scope['searchTerms']:
            for page in range(1,4):
                url=panel.dc.BASE+'/mgallery/board/lists/?'+urlencode(dict(id='mf',page=page,s_type='search_subject_memo',s_keyword=term))
                response=client.request(url)
                if response is None:
                    pages.append(dict(url=url,status='unavailable'));break
                soup=panel.BeautifulSoup(response.content,'html.parser');dates=[]
                for row in soup.select('tr.ub-content.us-post'):
                    num=row.select_one('.gall_num');stamp=row.select_one('.gall_date[title]');title=row.select_one('.gall_tit a')
                    rid=row.get('data-no','')
                    if not num or num.get_text(strip=True)!=rid or not rid.isdigit() or not stamp or row.get('data-type') in ('icon_notice','icon_survey'):
                        continue
                    day=datetime.fromisoformat(stamp['title']).date().isoformat();dates.append(day)
                    if str(args.start)<=day<=str(args.end):
                        roots[rid]=dict(at=stamp['title'],title=title.get_text(' ',strip=True) if title else '',query=term)
                pages.append(dict(url=url,status='read',datedRows=len(dates)))
                save(run.folder/'listed.json',dict(roots=roots,pages=pages))
                if not dates or min(dates)<str(args.start):
                    break
        checks=[]
        for rid,data in sorted(roots.items(),key=lambda x:x[1]['at'],reverse=True)[:args.quota]:
            status,rows=panel.capture(client,rid,None)
            run.add(rows)
            checks.append(dict(id=rid,status=status,documents=len(rows),query=data['query']))
            run.result['threads']=checks
            run.flush()
            print(data['at'],data['title'],status,len(rows),flush=True)
        run.flush('complete')
    except Exception as exc:
        run.flush('partial' if run.rows else 'failed',exc)
        raise
    finally:
        print('CAPTURE',run.folder/'capture.json',len(run.rows),flush=True)

if __name__=='__main__':
    main()
