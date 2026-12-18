"""Refresh dated mf threads and every public comment/reply."""
from collections import defaultdict
from monitor_collection import Capture, arguments
import collect_published_fashion_panel as panel

def main():
    args = arguments(__doc__, 3)
    run = Capture('dcinside-mf', args, dict(source='dcinside', url=panel.BOARD,
        reason='남자 의류·코디 전용 게시판. 일반·착샷·질문·리뷰를 게시 시각으로 확인.',
        selection='날짜별 일반글 중 게시 시각이 이른 고정 개수. 공지·설문 제외. 키워드·댓글 수·감정은 선정에 쓰지 않으며 삭제 글은 대체하지 않음.',
        commentScope='선정 원글의 공개 댓글·대댓글 전 페이지. 각 게시 시각과 부모 ID 보존. 제공 총수와 고유 댓글 ID 대조.'))
    try:
        archive = panel.dc.Archive(run.folder)
        archive.db.execute('CREATE TABLE IF NOT EXISTS verified_threads(id TEXT PRIMARY KEY,count INTEGER,payload TEXT)')
        client = panel.dc.Client(archive, 2)
        roots = panel.list_roots(client, str(args.start), str(args.end), run.folder)
        groups = defaultdict(list)
        for rid, stamp in roots.items():
            groups[stamp[:10]].append((stamp, int(rid)))
        for day in run.days(args):
            checks = []
            selected = sorted(groups[day])[:args.quota]
            for _, rid in selected:
                status, rows = panel.capture(client, str(rid), None)
                run.add(rows)
                checks.append(dict(id=rid, status=status, documents=len(rows)))
            complete = len(selected)==args.quota and all(c['status']=='complete' for c in checks)
            run.result['days'].append(dict(day=day, threads=checks, complete=complete,
                commentsComplete=complete, partialDay=day==run.scope['dataCutoff'][:10], listed=len(groups[day])))
            run.flush()
            print(day, checks, flush=True)
        run.flush('complete')
    except Exception as exc:
        run.flush('partial' if run.rows else 'failed', exc)
        raise
    finally:
        print('CAPTURE', run.folder/'capture.json', len(run.rows), flush=True)

if __name__=='__main__':
    main()
