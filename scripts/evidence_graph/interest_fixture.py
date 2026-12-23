"""Fixed synthetic panel for the selectable interest board, independent of the ledger."""
from datetime import date, datetime, time, timedelta

from discovery.store import KST

FIRST = date(2026, 9, 15)
LAST = date(2026, 12, 7)
SOURCES = {'style': '스타일링 SNS', 'look': '착장 커뮤니티', 'review': '구매 후기 게시판'}


def ringer_reviews(day):
    """Synthetic originals and replies. The questionnaire reads their text and thread IDs."""
    cases = {
        date(2026, 12, 5): [
            ('a', '가', None, '이 티셔츠의 링거 디테일이 불편해요. 오후가 되니 소매 끝에 자국이 남았어요.'),
        ],
        date(2026, 12, 6): [
            ('a', '가', None, '이 티셔츠의 링거 디테일이 불편해요. 팔을 들 때 소매 끝이 조여요.'),
            ('b', '나', 'a', '저도 이 티셔츠의 링거 디테일이 답답해요. 소매 끝이 팔에 딱 붙어요.'),
            ('c', '가', 'b', '다시 입어 봐도 티셔츠의 링거 디테일이 불편해요. 같은 소매 끝 얘기예요.'),
        ],
        date(2026, 12, 7): [
            ('a', '다', None, '티셔츠의 링거 디테일이 불편해요. 출근할 때 입었더니 소매 끝이 팔을 눌러요.'),
            ('b', '라', None, '산책할 때 입은 티셔츠의 링거 디테일이 답답해요. 소매 끝에 자국이 남아요.'),
            ('c', '마', None, '어제 산 티셔츠의 링거 디테일이 불편해요. 팔을 구부릴 때 소매 끝이 조여요.'),
        ],
    }
    prefix = f'fixture-ringer-{day}-'
    roots = {}
    for hour, (suffix, author, parent, text) in enumerate(cases.get(day, ()), start=9):
        ident = prefix + suffix
        root = roots[parent] if parent else ident
        roots[suffix] = root
        stamp = datetime.combine(day, time(hour), KST).isoformat()
        yield dict(id=ident, record_id=ident, source='review', source_key='review:' + ident,
                   root_id=root, parent_id=prefix + parent if parent else None,
                   author_key='fixture-ringer-author-' + author, text=text, day=str(day),
                   first_observed_at=stamp, published_at=stamp, provenance='synthetic',
                   record_type=('post' if not parent else 'comment' if root == prefix + parent else 'reply'))


def sample(day, source):
    n = (day - FIRST).days
    recent = (LAST - day).days
    rows = [
        '오늘의 코디를 기록해요.', '셔츠를 코트 안에 입었어요.', '신발 사이즈 후기를 남겼어요.',
        '가방을 들고 산책했어요.', '세탁법을 문의했어요.', '오래 입은 옷을 정리했어요.'
    ]
    if n % 3 == 0:
        rows.append('스트라이프 셔츠는 색 조합이 마음에 들어요.')
    if n % 8 == 0:
        rows.append('크롭 가디건을 매장에서 입어봤어요.')
    if n % 7 == 0:
        rows.append('시어쉘 패딩이 좋아요.')
    if 2 <= recent <= 6 and source != 'review':
        rows.extend(['제니가 입은 크롭티를 살펴봤어요.', '제니 크롭티 어디 거예요?'])
    if recent < 7:
        clothes = ('재킷','가디건') if source=='review' else ('티셔츠','재킷')
        opinion = '불편해요' if source=='style' else '좋아요'
        for item in clothes:
            subject = '이' if item in ('재킷','가디건') else '가'
            rows.append(f'크롭 {item}{subject} {opinion}.')
        if source=='review':
            rows.extend(['재킷은 크롭 기장이 좋아요.', '가디건은 크롭 기장이 불편해요.'])
    if recent < 3:
        rows.extend(['주우재가 입은 시어쉘 패딩을 봤어요.', '시어쉘 패딩이 마음에 들어요.'])
    if recent == 0 and source == 'look':
        rows.extend(['제니 사진을 오늘 또 봤어요.', '저도 제니 봤어요.', '제니 소식이네요.',
                     '제니 패딩 어디 거예요?', '제니가 입은 검정 패딩이었다고 적혀 있어요.'])
    if recent == 0 and source == 'style':
        rows.extend(['제니가 나온 패션 영상을 봤어요.', '오늘 스냅에 제니도 나왔네요.',
                     '제니 공항 사진이 올라왔어요.', '제니 사진인가요?'])
    if recent < 2 and source=='review':
        rows.extend(['#민희진티 줄무늬를 살펴봤어요.', '크롭티 위에 일반 재킷을 입었어요.'])
    if recent == 0 and source in ('look','review'):
        # A deliberately unregistered surface with neither hashtag nor naming cue.
        rows.append('버블결 카디건을 입어봤어요.' if source=='look' else '버블결 재킷을 골랐어요.')
    if recent == 1 and source=='look':
        rows.append('버블결 셔츠를 매장에서 입어봤어요.')
    for index, text in enumerate(rows):
        ident=f'{source}-{day}-{index+1:02d}'
        # Background sentences repeat by design. Each root has a unique editorial
        # caption and the reply group shares one parent without inheriting its outfit.
        group=source=='look' and recent==0 and '제니' in text
        is_root=group and text.startswith('제니가 입은 검정')
        reply=group and not is_root
        root=f'{source}-{day}-jennie' if group else ident
        if is_root:ident=root
        if not reply:
            text=f'{text} 착용 기록 {day.month}월 {day.day}일 {index+1}번.'
        stamp=datetime.combine(day,time(8+(index%13),index%60),KST).isoformat()
        yield dict(id='fixture-'+ident,record_id=ident,source=source,source_key=source+':'+ident,
                   root_id=root,author_key=f'{source}-a{(n*7+index*3)%53}',text=text,day=str(day),
                   first_observed_at=stamp,published_at=stamp,record_type='comment' if reply else 'post',
                   provenance='synthetic',parent_id=root if reply else None)
    if source == 'review':
        yield from ringer_reviews(day)


def records(start, end):
    day=max(start,FIRST)
    while day<=min(end,LAST):
        for source in SOURCES:
            yield from sample(day,source)
        day+=timedelta(days=1)
