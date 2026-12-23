"""Restyle archived synthetic text while keeping document identity and evidence spans."""

from bisect import bisect_left
from hashlib import blake2s
import re


# The templates below came from the frozen generators. Keep the garment,
# attribution, and actual opinion, and drop generic framing where it repeats.
OPENING = re.compile(
    r"^(?:출근 전에 입어봤어요|주말에 매장에서 비교했어요|집에 있던 옷과 맞춰봤어요|"
    r"산책할 때 입어봤어요|사진과 실제 느낌을 비교했어요|친구와 이야기하다 적어봐요|"
    r"이번에 받은 옷을 확인했어요|옷장 정리하면서 살펴봤어요)[.] "
)
FRAME = re.compile(
    r"^(?:오늘의 착장 기록|실물 받아 보고 든 생각|오늘 출근룩 올려봐요|"
    r"내돈 주고 산 후기|두 번째 컷도 같이 봐줘요|다들 이런 날 뭐 입으세요\?)[.] "
)
TAIL = re.compile(
    r" (?P<extra>작은 사이즈도 궁금해요|길이가 다른 것도 보고 있어요|밝은 곳에서 한 번 더 비교했어요|"
    r"다른 색도 비교해 보고 싶어요|가격과 세탁 방법도 찾아봤어요|"
    r"다른 색도 입어보고 정하려고요|다음에는 평소 신는 신발과 맞춰볼게요|"
    r"옷장에 있는 옷부터 맞춰봤어요|오후 자연광에서도 한 번 더 봤어요|"
    r"주말에 다시 입어볼 생각이에요)[.]$"
)

# A short site comment, a chat message, and a forum review have different
# rhythms. Vary sentence endings and emphasis within each register.
COMMUNITY = {
    '이에요': ('임', '이더라', '이야'), '예요': ('야', '더라', '임'),
    '봤어요': ('봤음', '봤어', '봤음'), '했어요': ('했음', '했어', '했음'),
    '있어요': ('있음', '있더라', '있어'), '없었어요': ('없었음', '없더라', '없었어'),
    '보여요': ('보임', '보이더라', '보여'), '비쳐요': ('비침', '비치더라', '비쳐'),
    '좋아요': ('좋음', '좋더라', '좋아'), '예뻐요': ('예쁨', '예쁘더라', '예뻐'),
    '불편해요': ('불편함', '불편하더라', '불편해'), '아쉬워요': ('아쉬움', '아쉽더라', '아쉬워'),
    '부담스러워요': ('부담됨', '부담스럽더라', '부담스러워'), '어려워요': ('어려움', '어렵더라', '어려워'),
    '궁금해요': ('궁금함', '궁금해서 물어봄', '궁금해'), '들어요': ('듦', '들더라', '들어'),
    '따뜻해요': ('따뜻함', '따뜻하더라', '따뜻해'), '편해요': ('편함', '편하더라', '편해'),
    '싫어요': ('싫음', '별로더라', '싫어'), '아니에요': ('아님', '아니더라', '아니야'),
    '추천해요': ('추천함', '추천', '추천해'), '입어보세요': ('입어봐', '입어보셈', '입어보는 거 추천'),
    '주세요': ('좀', '부탁함', '줄 사람'), '할까요': ('할까', '하면 됨', '하려나'),
    '인가요': ('임', '인가', '이야'), '나요': ('나', '나', '나요'),
    '네요': ('네', '네', '더라'),
}
CHAT = {
    '이에요': ('이에요', '이더라고요', '이네요'), '좋아요': ('좋더라고요', '좋아요', '좋네요'),
    '예뻐요': ('예쁘네요', '예뻐요', '예쁘더라고요'), '봤어요': ('봤네요', '봤어요', '봤어요'),
    '불편해요': ('불편하더라고요', '불편해요', '불편하네요'),
    '아쉬워요': ('아쉽네요', '아쉬워요', '아쉽더라고요'), '궁금해요': ('궁금하네요', '궁금해요', '궁금합니다'),
    '추천해요': ('추천해요', '추천합니다', '추천이요'), '비쳐요': ('비치더라고요', '비쳐요', '비치네요'),
}
COLLOQUIAL = {
    '같은 글에 댓글 남겨요. ': '',
    '조금 아쉬': '좀 아쉬', '조금 부담': '좀 부담',
    '은은하게 비치는 시어쉘 겉감': '살짝 비치는 시어쉘 겉감',
    '시어쉘 겉감 때문이 아니라': '시어쉘 겉감 때문은 아니고',
    '비치는 겉감 때문이 아니라': '비치는 겉감 때문은 아니고',
    '안쪽 충전재가 은은하게 비쳐요': '안에 충전재가 살짝 비쳐요',
    '다른 회사 옷에서도 이 겉감이 궁금해요': '다른 브랜드도 이 겉감 쓰는지 궁금해요',
    '입체적인 느낌이': '올라온 질감이',
}
COLLOQUIAL_RX = re.compile('|'.join(map(re.escape, COLLOQUIAL)))
REACTION_WORDING = {
    '피팅 사진에서 봤는데': ('착샷 보니까', '입은 사진 봤는데', '착샷에선'),
    '다른 색과 나란히 놓고 보니': ('딴 색이랑 같이 보니까', '다른 색 옆에 놓고 보니', '색깔별로 놓고 보니까'),
    '눈여겨봤는데': ('유심히 봤는데', '자세히 보니까', '좀 뜯어봤는데'),
    '사진을 확대해 봤는데': ('사진 줌 땡겨 봤는데', '사진 키워봤더니', '사진 확대하니까'),
    '최근에 관심이 생겼어요': ('요새 좀 눈에 들어옴', '요즘 눈이 가네', '요즘 좀 끌림'),
    '비교해 보려고요': ('비교해 볼라고', '비교해 볼 거임', '비교해 보려구'),
    '선택했어요': ('골랐음', '이걸로 골랐어', '이쪽으로 골랐어'),
    '맞춰봤어요': ('맞춰봄', '맞춰봤어', '맞춰봤음'),
    '살펴봤어요': ('쭉 봤음', '좀 봤어', '찬찬히 봤음'),
    '확인했어요': ('확인함', '확인했어', '직접 확인함'),
    '보고 있어요': ('보고 있음', '보는 중', '보고 있어'),
    '마음에 들어요': ('맘에 듦', '맘에 들더라', '나름 맘에 들어'),
    '무늬가 생각한 것보다 커서 코디하기': ('무늬가 생각보다 커서 맞춰 입기', '무늬가 생각보다 커서 코디하기', '무늬가 예상보다 커서 코디하기'),
    '등판 글자가 너무 커서': ('등에 글씨가 너무 커서', '등 쪽 글자 크기가 너무 커서', '등판 글씨가 과하게 커서'),
    '빛이 비칠 때 겉감 안쪽이 살짝 보이는 게': ('빛 받으면 겉감 안이 살짝 보이는 게', '빛에 겉감 안쪽 살짝 보이는 게', '빛 받으니까 겉감 안쪽 살짝 비치는 게'),
    '안쪽 주머니 윤곽까지 보여서': ('안주머니 모양까지 비쳐서', '속주머니 모양까지 보여서', '안쪽 주머니 모양까지 다 보여서'),
}
REACTION_RX = re.compile('|'.join(map(re.escape, REACTION_WORDING)))
INTENSE = {'좋아요': '존나 좋음', '예뻐요': '개예쁨', '불편해요': 'ㅈㄴ 불편함', '싫어요': '진짜 개싫음'}
ENDING_RXS = [
    re.compile(r'(?<![가-힣])(?:' + '|'.join(sorted(words, key=len, reverse=True)) + r')(?=[.!?…\n\s]*(?:[.!?…\n]|$))')
    for words in (COMMUNITY, CHAT)
]
ATTACHED_ENDING = re.compile(r'(?:봤어요|했어요|보여요|비쳐요|이에요|예요|있어요|없었어요|들어요|주세요|인가요|나요|네요)(?=[.!?…\n\s]*(?:[.!?…\n]|$))')


class SyntheticVoice:
    def __init__(self, originals):
        self.originals = set(originals)
        self.edited = {}

    def render(self, text, native_id, source):
        # Repeated archive text can keep repeating. Distinct documents must
        # not become identical just because their openings were edited out.
        for attempt in range(5):
            body, position = restyle(text, native_id, source, attempt)
            if body != text and body not in self.originals and self.edited.get(body, text) == text:
                self.edited[body] = text
                return body, position
        return text, None


def restyle(text, native_id, source, attempt=0):
    """Return the new body and a mapper from old character offsets to new ones."""
    pick, variation, emphasis, framing = blake2s(f'{source}/{native_id}/{attempt}'.encode(), digest_size=4).digest()
    chat = pick % 10 >= 6
    endings = CHAT if chat else COMMUNITY
    pattern = ENDING_RXS[chat]
    edits = {}

    def add(match, replacement):
        if match.group() != replacement:
            edits[match.start()] = (match.end(), replacement)

    opening = OPENING.match(text) or FRAME.match(text)
    tail = TAIL.search(text)
    if opening and framing % 4 != 0:
        add(opening, '')
    if tail and framing % 2 != 0:
        add(tail, '')
    for match in COLLOQUIAL_RX.finditer(text):
        # Keep the literal detail-context cue used for 시어쉘.
        add(match, COLLOQUIAL[match.group()])
    if not chat:
        for match in REACTION_RX.finditer(text):
            add(match, REACTION_WORDING[match.group()][variation % 3])
    matches = list(pattern.finditer(text))
    if not chat:
        matches.extend(ATTACHED_ENDING.finditer(text))
    for match in matches:
        word = match.group()
        tone = endings[word][(variation + text.count('.', 0, match.start())) % 3]
        if not chat and emphasis < 19 and word in INTENSE:
            tone = INTENSE[word]
        add(match, tone)

    parts, starts, ends, offsets, lengths = [], [], [], [], []
    cursor = shift = 0
    for start, (end, replacement) in sorted(edits.items()):
        if start < cursor:
            continue
        parts.extend((text[cursor:start], replacement))
        starts.append(start)
        ends.append(end)
        offsets.append(shift)
        lengths.append(len(replacement))
        shift += len(replacement) - (end - start)
        cursor = end
    parts.append(text[cursor:])

    def position(index):
        if index is None:
            return None
        edit = bisect_left(ends, index)
        if edit == len(starts):
            return index + shift
        start = starts[edit]
        if index <= start:
            return index + offsets[edit]
        return start + offsets[edit] + (index - start) * lengths[edit] // (ends[edit] - start)

    return ''.join(parts), position
