"""Refresh approved /fashion threads and the complete public comment widget."""
from collections import Counter, defaultdict
from urllib.error import HTTPError
from monitor_collection import ROOT, TEAM, Capture, arguments, load_module

def main():
    args = arguments(__doc__, 3)
    source = TEAM/'scripts/fashion_collectors/theqoo.py'
    capture = load_module('published_fashion_capture', source)
    run = Capture('theqoo-fashion', args, dict(source='theqoo_fashion', url=capture.BOARD,
        reason='공식 패션 전용 게시판의 코디·의류 구매·착용 후기와 공개 댓글.',
        selection='날짜별 일반글을 게시 순번이 낮은 순으로 고정 개수 선정. 공지·광고 제외. 키워드·인기·감정은 선정에 쓰지 않음. 삭제 글은 대체하지 않음.',
        commentScope='공개 댓글 위젯 전 페이지. 원문 ID·작성일·지목 번호 보존. 익명 작성자는 미확인 유지.'))
    capture.HERE, capture.BEGIN, capture.END = run.folder, args.start, args.end
    try:
        reader = capture.Reader('', base=capture.HOST)
        listing = capture.list_roots(reader)
        groups = defaultdict(list)
        for rid, (day, ordinal) in listing.items():
            groups[day].append((ordinal, rid))
        for day in run.days(args):
            stats, checks = Counter(), []
            selected = sorted(groups[day])[:args.quota]
            for _, rid in selected:
                try:
                    rows, skipped, audit = capture.thread(reader, rid, day)
                except HTTPError as exc:
                    if exc.code not in (404, 410):
                        raise
                    stats['unavailable'] += 1
                    checks.append(dict(rootId='theqoo:fashion:post:'+rid, status='unavailable'))
                    continue
                run.add(rows)
                stats.update(skipped)
                checks.append(audit)
            complete = len(selected)==args.quota and not any(stats[k] for k in ('unavailable','undated','commentCountMismatch','unmatured'))
            run.result['days'].append(dict(day=day, selected=[rid for _,rid in selected], threads=checks,
                missing=dict(stats), complete=complete, commentsComplete=complete,
                partialDay=day==run.scope['dataCutoff'][:10], listed=len(groups[day])))
            run.flush()
            print(day, len(checks), len(run.rows), dict(stats), flush=True)
        run.flush('complete')
    except Exception as exc:
        run.flush('partial' if run.rows else 'failed', exc)
        raise
    finally:
        print('CAPTURE', run.folder/'capture.json', len(run.rows), flush=True)

if __name__=='__main__':
    main()
