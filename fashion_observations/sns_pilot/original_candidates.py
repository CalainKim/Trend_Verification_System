"""Bind ontology candidates and model sentiment spans to offsets in the unchanged original."""

import csv
import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from mention_actions import QUOTED, THIRD_PARTY
from mention_extraction import SYSTEM, TAIL, Term, _matches, _specific, vocabulary
from social_praise import (AXIS_TERMS, COLOR_SUFFIX, NON_WEAR, PROMO, USER_TEXT_TYPES,
                          axis_mentions, direct_opinion)


# AI Hub predicts fine review aspects. Some ontology axes are more specific than a
# predicted aspect; a nearby, explicitly named feature is still required.
ASPECTS = {
    "color": {"색상"}, "color_effect": {"색상", "디자인"}, "pattern": {"디자인"},
    "material": {"소재", "촉감", "착용감"}, "textile": {"소재", "촉감", "두께", "디자인"},
    "finish": {"소재", "촉감", "두께", "기능", "기능성", "디자인"},
    "fit": {"핏", "착용감", "사이즈", "치수/사이즈"}, "leg_shape": {"핏", "디자인"},
    "length": {"길이", "사이즈/폭/길이/두께", "핏"}, "rise": {"길이", "착용감", "핏"},
    "detail": {"디자인", "수납", "기능", "사용성/편의성"}, "form": {"디자인", "핏"},
    "collar": {"디자인", "착용감"}, "neck": {"디자인", "착용감"}, "sleeve": {"길이", "디자인"},
    "shoulder": {"핏", "디자인"}, "style": {"디자인"}, "waistband": {"착용감", "신축성", "디자인"},
    "closure": {"사용성/편의성", "디자인"}, "tuck": {"디자인", "핏"}, "fill_type": {"소재", "기능"},
    "function": {"기능", "기능성"}, "care": {"사용성/편의성"}, "intended_layer": {"활용성"},
}
WEIGHT = {"무게"}
WEIGHT_WORD = re.compile(r"가[볍벼][가-힣]*")
DENIM_HEAD = re.compile(r"(?<![가-힣A-Za-z])(?:스키니|스트레이트|부츠컷|배기|와이드|슬림|플레어|크롭)\s*진")
GRAPHIC_NOUN = re.compile(r"(?<![가-힣])(?:일러스트|삽화|그림)(?=$|[^가-힣]|[이을은도의과])")
VISUAL_NOUN = r"(?:느낌|인상|분위기|색감|색상|컬러|색깔|코디|연출|무드|이미지|톤|색채)"
VISUAL_SUBJECT = re.compile(VISUAL_NOUN + r"(?:가|이|은|는|도|를|을)?\s*(?:(?:조금|약간|좀|너무|굉장히|상당히)\s*)*$")
VISUAL_EFFECT = re.compile(r"\s*(?:" + VISUAL_NOUN + r"|다가[가갈]|연출|코디|매치|레이어드|스타일링|포인트)")
PHYSICAL_WEIGHT = re.compile(r"무게|중량|그램|킬로|들어\s*보|들어\s*봤|입었을\s*때\s*(?:어깨|몸)|어깨에")
CAPTION_PANTS = re.compile(r"(?<![가-힣A-Za-z])(?:팬치|펜츠)")
UNMAPPED_SHOES = re.compile(r"(?<![가-힣A-Za-z])더비(?:\s*슈즈)?")
COLOR_EXCLUSION = re.compile(r"\s*(?:컬러|색상|색깔)?\s*(?:에서|보다|대신|말고)")
PALETTE_PRAISE = re.compile(r"(?:컬러|색상|톤|색감)\s*(?:조합|매치)|잘\s*어울[리려]|톤온톤")
COORDINATED_ITEM = re.compile(r"(?:[이]?랑|와|과|하고)(?:도|는)?\s*(?:(?:아주|참|너무|굉장히|잘)\s*)*(?:어울|매치|조합|코디|맞추)")
OVERALL = re.compile(r"(?:전체적|전반적)(?:으로|인)?\s*(?:핏|디자인|스타일|실루엣|느낌)")
OUTFIT_SUBJECT = re.compile(r"(?:코디|착장|조합|매치)(?:가|이|는|도)\s*[^.!?。！？]{0,22}?(?:멋|좋|예[쁘뻐]|이[쁘뻐]|마음에|맘에|잘\s*어울)")
SUBJECT_CHANGE = re.compile(r"때문에|(?:컬러|색상|소재|느낌)인데|레이어드하고|매치해도|(?:이너|인어|아우터)(?:는|로|를)")
PART = r"(?:(?:앞|뒤|뒷|양|안|옆|속)\s*)?(?:주머니|포켓|소맷단|소매|몸판|옷깃|카라|후드|허리|밑단|등판|앞판|뒤판|안감|겉감|안쪽)"
LOCATIVE = re.compile(r"(?<![가-힣A-Za-z])(?P<part>" + PART + r"(?:\s*(?:부분|안쪽|속|끝|입구))?)"
                      r"\s*(?:에(?:는|도)?|의)\s*(?:(?:덧댄|넣은|댄|들어간|적용한)\s*)?$")
SURFACE_AXES = {"finish", "textile", "material", "fill_type"}
SEPARATE_EVALUATION = re.compile(
    r"[,;，]|지만|반면|그런데|하지만|있(?:는데|지만)|(?:들어|넣어|적용되)[가-힣]*(?:고|는데)\s"
    r"|(?:주머니|포켓|허리|소매|지퍼|색상|크기|깊이|가격|핏)(?:이|가|은|는)\s*"
)
OPINION_WORD = re.compile(
    r"좋|예[쁘쁜뻐뻤쁨]|이[쁘쁜뻐뻤쁨]|편[하해한했]|편안|불편|멋[있지진져]|"
    r"마음에|맘에|만족|귀[엽여욥]|훌륭|매력|아쉽|별로|싫|추천[하해드]|사랑|"
    r"마음이|마음까지|장점|단점|고급[스럽스러져]|잘\s*(?:어울|맞|어울려)|"
    r"따뜻|따듯|포근|시원[하해한했]|가[볍벼]|부드[럽러]|튼튼|유용|미쳤|보들|까슬|"
    r"맘먹|활용[도성]|실용|스럽게\s*떨어|취향|끌[린려리]|괜찮|살리고|잘\s*빠|"
    r"(?<![a-z])(?:love|lovely|beautiful|excellent|dislike|uncomfortable)\b", re.I
)
PRICE_PRAISE = re.compile(r"(?:가격|할인|가성비)(?:이|가|은|는|도)?\s*(?:정말\s*|너무\s*)?(?:싸|저렴|좋|나쁘|별로)")
UNCERTAIN = re.compile(
    r"[?？]|(?:인가요|일까요|을까요|나요|좋을까|좋을지|모르겠|궁금|좋다던데|좋다더라)"
    r"|(?:였다면|하다면|한다면|했으면|좋으면|좋겠다|좋겠어|예쁘면)"
)
SET_PRAISE = re.compile(r"(?:조합|코디|착장|매치)(?:가|는|이|도)?\s*(?:너무\s*)?(?:예[쁘뻐]|좋|이[쁘뻐]|맘에)")
TERMINATOR = re.compile(r"[.!?。！？]+(?=\s|$)|(?<=[가-힣])[.!?。！？]+|(?:\r?\n){2,}|>>")
LINE_TERMINATOR = re.compile(TERMINATOR.pattern + r"|\r?\n")
SOCIAL_BREAK = re.compile(r"(?<=[가-힣])(?<=(?:는데))\s+(?=[가-힣][^\n.!?]{0,100}[?？])")
TIMESTAMP = re.compile(r"\s*(?:\d{1,2}:){1,2}\d{2}(?!\d)")
NEW_SUBJECT = re.compile(r"\s*(?:(?:다음|다른|반대로|그런데)\s+)?(?P<noun>[가-힣A-Za-z]{2,12})(?:은|는)\s+")
SOFT_PREDICATE = re.compile(r"\s*(?:(?:정말|엄청|너무|완전|제일|진짜|딱)\s*)*"
                            r"(?:예[쁘쁜뻐뿌]|이[쁘쁜뻐뿌]|좋|매력|취향|모에|마음에|맘에)")


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    key: str


@dataclass
class Sentence:
    start: int
    end: int
    items: list
    features: list


def _words(text, start, end, transcript, social=False):
    # Preserve one character per original newline, including cue boundaries.
    view = re.sub(r"[\r\n]", " ", text[start:end])
    hits = list(_matches(view))
    # Common caption spellings are target mentions only inside transcripts.
    # A shoe outside the catalogue can block attaching its color to nearby pants.
    extra_heads = [(UNMAPPED_SHOES, "")]
    if social:
        extra_heads.append((DENIM_HEAD, "trousers.jeans"))
    if transcript:
        extra_heads.append((CAPTION_PANTS, "trousers.trousers"))
    for pattern, key in extra_heads:
        for match in pattern.finditer(view):
            tail = view[match.end():]
            if not re.match(r"[가-힣A-Za-z]", tail) or TAIL.match(tail):
                hits.append((*match.span(), Term("garment", key)))
    heads = _specific(h for h in hits if h[2].kind == "garment")
    items = [Hit(start + a, start + b, tag.concept) for a, b, tag in heads
             if not (a == 0 and not tag.concept and re.match(r"\s*[:\t]", view[b:]))]
    features = {Hit(start + a, start + b, tag.concept) for a, b, tag in hits
                if tag.kind == "attribute" and tag.axis != "market_name"}
    if social:
        for match in GRAPHIC_NOUN.finditer(view):
            features.add(Hit(start + match.start(), start + match.end(), "detail.graphic"))
        for a, b, key in axis_mentions(view):
            features.add(Hit(start + a, start + b, key))
        # Preserve the ontology value in colloquial compounds like '카키색이'.
        for match in COLOR_SUFFIX.finditer(view):
            for a, b, tag in _matches(match[1]):
                if a == 0 and b == len(match[1]) and tag.axis == "color":
                    features.add(Hit(start + match.start(), start + match.end(), tag.concept))
    for match in WEIGHT_WORD.finditer(view):
        before, after = view[:match.start()], view[match.end():]
        if (VISUAL_SUBJECT.search(before) or VISUAL_EFFECT.match(after)) and not PHYSICAL_WEIGHT.search(before[-35:]):
            continue
        features.add(Hit(start + match.start(), start + match.end(), "outerwear.function.lightweight"))
    return Sentence(start, end, items, sorted(features, key=lambda h: (h.start, -h.end, h.key)))


def _sentences(text, lo, hi, transcript, social=False):
    """Never cross a chapter or lose character offsets to whitespace normalization."""
    cursor = lo
    marks = TERMINATOR if transcript else LINE_TERMINATOR
    boundaries = list(marks.finditer(text, lo, hi))
    if social:
        boundaries = sorted(boundaries + list(SOCIAL_BREAK.finditer(text, lo, hi)), key=lambda m: m.start())
    for mark in boundaries:
        if mark.start() < cursor:
            continue
        # Line wrapping can split a topic from its predicate, e.g.
        # "바지의 리본이\n너무 매력적이에요". Blank lines remain hard boundaries.
        if (social and mark.group() in ("\n", "\r\n")
                and re.search(r"(?:이|가|은|는|도|까지)\s*$", text[cursor:mark.start()])
                and SOFT_PREDICATE.match(text[mark.end():hi])):
            continue
        end = mark.start() if mark.group() == ">>" else mark.end()
        if text[cursor:end].strip():
            yield _words(text, cursor, end, transcript, social)
        cursor = mark.end()
    if text[cursor:hi].strip():
        yield _words(text, cursor, hi, transcript, social)


def _read(path):
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as src:
            yield from csv.DictReader(src)


def _distance(a, b, c, d):
    return max(0, a - d, c - b)


def _trim(text, a, b):
    while a < b and text[a].isspace():
        a += 1
    while a < b and text[b - 1].isspace():
        b -= 1
    return a, b


def _local_scope(text, sentence, feature, axis):
    if axis not in SURFACE_AXES:
        return None
    lo = max(sentence.start, feature.start - 50)
    match = LOCATIVE.search(text[lo:feature.start])
    if match:
        a, b = match.span("part")
        return Hit(lo + a, lo + b, match["part"])
    return None


def _within(hit, scope):
    return scope is not None and scope.start <= hit.start < hit.end <= scope.end


def _new_topic(text, sentence):
    clause = text[sentence.start:sentence.end]
    if TIMESTAMP.match(clause):
        return True
    subject = NEW_SUBJECT.match(clause)
    if not subject:
        return False
    # A new unidentified product is not the preceding garment. An attribute
    # topic ("색감은 좋아요") can still refer to the garment already identified.
    a = sentence.start + subject.start("noun")
    b = sentence.start + subject.end("noun")
    return not any(h.start <= a < b <= h.end for h in sentence.features)


def _summarizes_value(text, feature, sentence, axes):
    if feature.key not in AXIS_TERMS:
        return False
    for h in sentence.features:
        if h.key in AXIS_TERMS or h.end > feature.start:
            continue
        gap = text[h.end:feature.start]
        if axes.get(h.key) == feature.key and not gap.strip():
            return True
        if feature.key == "detail" and re.fullmatch(r"\s*까지(?:도)?\s*", gap):
            return True
    return False


def _direct_surface_opinion(text, feature, a, b):
    if b <= feature.end:
        return False
    # If the tagger starts after the feature name, allow just its grammatical
    # ending between the feature and the evaluated expression.
    if a > feature.end and not re.fullmatch(r"\s*(?:[이가은는도]|까지(?:도)?|가공|처리)?\s*", text[feature.end:a]):
        return False
    continuation = text[feature.end:b]
    if SEPARATE_EVALUATION.search(continuation):
        return False
    return bool(OPINION_WORD.search(continuation))


class CandidateBuilder:
    def __init__(self, directory):
        directory = Path(directory)
        core, modules = vocabulary(SYSTEM / "fashion_mvp")
        self.axis_rules = core["axis_rules"]
        self.item_ids = {key for items, _ in modules.values() for key in items}
        self.labels, self.axes, self.allowed = {}, {}, {}
        for group, (items, axes) in modules.items():
            self.allowed[group] = set()
            self.labels.update({key: term["label"] for key, term in items.items()})
            for axis, concepts in axes.items():
                if axis in self.axis_rules and "garment" in self.axis_rules[axis]["targets"]:
                    self.allowed[group].add(axis)
                    if axis in AXIS_TERMS:
                        self.labels[axis] = AXIS_TERMS[axis][0]
                    self.axes[axis] = axis
                for key, term in concepts.items():
                    self.labels[key] = term["label"]
                    self.axes[key] = axis
                    self.allowed[group].add(key)
        self.chapters = defaultdict(list)
        self.comment_chapters = {}
        by_key = {}
        for row in _read(directory / "youtube_chapters.csv"):
            by_key[row["video_id"], row["chapter_index"]] = row
            if row["first_cue_index"] and row["last_cue_index"]:
                self.chapters[row["video_id"]].append(row)
        for row in _read(directory / "youtube_chapter_comments.csv"):
            if row["link_status"] == "matched":
                chapter = by_key.get((row["video_id"], row["chapter_index"]))
                self.comment_chapters.setdefault((row["video_id"], row["comment_id"]), []).append(chapter)

    def _sections(self, raw):
        text, video = raw["text"], raw.get("origin_id", "")
        if raw.get("record_type") != "transcript":
            linked = self.comment_chapters.get((video, raw.get("record_id", "")), [])
            yield 0, len(text), linked[0] if len(linked) == 1 else None
            return
        starts = [0] + [m.end() for m in re.finditer("\n", text)] + [len(text)]
        cursor = 0
        for ch in sorted(self.chapters.get(video, []), key=lambda c: int(c["first_cue_index"])):
            first, last = int(ch["first_cue_index"]) - 1, int(ch["last_cue_index"])
            if first < 0 or not first < last < len(starts):
                continue
            lo, hi = starts[first], starts[last]
            # A stale index must never assign old chapter subjects to changed captions.
            if lo < cursor or text[lo:hi].rstrip("\r\n") != ch["caption_text"].rstrip("\r\n"):
                continue
            if cursor < lo:
                yield cursor, lo, None
            yield lo, hi, ch
            cursor = hi
        if cursor < len(text):
            yield cursor, len(text), None

    @staticmethod
    def _target(text, f, sentence, previous, chapter, scope):
        items = [h for h in sentence.items if not _within(h, scope)]
        if f.key in AXIS_TERMS:
            # A later garment mentioned as a styling partner is not the owner.
            items = [h for h in items if h.start <= f.start or not re.match(
                r"\s*(?:하고|랑|와|과|안에|위에|속에)\s*(?:같이\s*)?(?:입|이너|걸치|매치)",
                text[h.end:sentence.end])]
        if items:
            by_distance = sorted(items, key=lambda h: _distance(h.start, h.end, f.start, f.end))
            nearest = by_distance[0]
            gap = _distance(nearest.start, nearest.end, f.start, f.end)
            if gap > 65 or any(h.key != nearest.key and _distance(h.start, h.end, f.start, f.end) == gap for h in by_distance[1:]):
                return "", "", sentence.start
            if f.end < nearest.start and SUBJECT_CHANGE.search(text[f.end:nearest.start]):
                return "", "", sentence.start
            return nearest.key, "", sentence.start
        if previous and len({i.key for i in previous.items}) == 1 and f.start - previous.items[-1].end < 85:
            return previous.items[-1].key, "", previous.start
        if chapter and chapter["chapter_kind"] == "item":
            ids = chapter["ontology_item_ids"].split("|")
            if len(ids) == 1:
                return ids[0], chapter["chapter_title"], sentence.start
        return "", "", sentence.start

    def _opinion(self, text, sentence, feature, target, spans, scope, located):
        axis = self.axes[feature.key]
        aspects = WEIGHT if feature.key in ("outerwear.function.lightweight", "outerwear.function.midweight") else ASPECTS.get(axis, set())
        votes = []
        for span in spans:
            a, b = span["start"], span["end"]
            if not (sentence.start <= a < b <= sentence.end and span["aspect"] in aspects):
                continue
            if scope and not _direct_surface_opinion(text, feature, a, b):
                continue
            # The location cannot claim the same opinion as a property explicitly
            # located there. An independent evaluation of the pocket still can.
            if any(_within(feature, part) and a <= surface.start < b for surface, part in located.items()):
                continue
            # "상품명 / 전체적으로 핏이 좋습니다" does not evaluate every
            # construction word in the title. The same feature can still have
            # its own subsequent mention, which is evaluated separately.
            if feature.end <= a and re.search(r"\s[/|]\s", text[feature.end:a+1]):
                continue
            if any(m.start() + sentence.start >= feature.end and a < sentence.start + m.end() + 24
                   and b > sentence.start + m.start()
                   for pattern in (OVERALL, OUTFIT_SUBJECT)
                   for m in pattern.finditer(text[sentence.start:sentence.end])):
                continue
            if aspects == WEIGHT:
                sentence_text = re.sub(r"[\r\n]", " ", text[sentence.start:sentence.end])
                if any((VISUAL_SUBJECT.search(sentence_text[:m.start()]) or VISUAL_EFFECT.match(sentence_text[m.end():]))
                       and not PHYSICAL_WEIGHT.search(sentence_text[max(0, m.start() - 35):m.start()])
                       and sentence.start + m.start() < b and a < sentence.start + m.end()
                       for m in WEIGHT_WORD.finditer(sentence_text)):
                    continue
            if axis == "color":
                if COLOR_EXCLUSION.match(text[feature.end:sentence.end]):
                    continue
                if COORDINATED_ITEM.match(text[feature.end:sentence.end]):
                    continue
                if len(sentence.items) > 1 and PALETTE_PRAISE.search(text[a:b]):
                    continue
                if any(h.key == target and feature.end <= h.start <= feature.end + 12
                       and COORDINATED_ITEM.match(text[h.end:sentence.end]) for h in sentence.items):
                    continue
            gap = _distance(a, b, feature.start, feature.end)
            if gap > 42:
                continue
            if any(item.key != target and not _within(item, scope)
                   and _distance(a, b, item.start, item.end) <= gap for item in sentence.items):
                continue
            rivals = [h for h in sentence.features if h.key != feature.key and not _within(h, scope)
                      and h.key not in AXIS_TERMS
                      and h.key in self.allowed.get(target.partition(".")[0], set())
                      and span["aspect"] in ASPECTS.get(self.axes[h.key], set())]
            if any(_distance(a, b, h.start, h.end) <= gap for h in rivals):
                continue
            votes.append((gap, a, b, span))
        if not votes:
            return {}
        # A broader competing-model label elsewhere in a long sentence cannot annul
        # a closer local span. Tied conflicting polarities remain reviewable.
        votes.sort(key=lambda v: v[:3])
        gap, a, b, span = votes[0]
        signs = {v[3]["polarity"] for v in votes if v[0] == gap}
        return dict(sentiment=span["polarity"] if len(signs) == 1 else "mixed", aspect=span["aspect"],
                    sentiment_text=text[a:b], sentiment_start=a, sentiment_end=b)

    def has_catalog_pair(self, item_id, feature_id):
        """Both IDs must belong to the actual garment module returned by vocabulary()."""
        return item_id in self.item_ids and feature_id in self.allowed[item_id.partition(".")[0]]

    def _mapped_features(self, raw):
        text = raw["text"]
        social = raw.get("record_type") in USER_TEXT_TYPES
        for lo, hi, ch in self._sections(raw):
            sentences = list(_sentences(text, lo, hi, raw.get("record_type") == "transcript", social))
            for i, sentence in enumerate(sentences):
                previous = sentences[i - 1] if i else None
                following = sentences[i + 1] if i + 1 < len(sentences) else None
                if previous and (">>" in text[previous.end:sentence.start] or
                                 re.search(r"\n\s*\n\s*$", text[previous.start:previous.end])):
                    previous = None
                if social and _new_topic(text, sentence):
                    previous = None
                if following and (">>" in text[sentence.end:following.start] or
                                  re.search(r"\n\s*\n\s*$", text[sentence.start:sentence.end])):
                    following = None
                scopes = {f: _local_scope(text, sentence, f, self.axes[f.key]) for f in sentence.features if f.key in self.axes}
                for f in scopes:
                    scope = scopes[f]
                    item, context, start = self._target(text, f, sentence, previous, ch, scope)
                    owner_end = sentence.end
                    if (not item and social and following and not sentence.items and not _new_topic(text, following)
                            and re.match(r"\s*(?:이|그|이런|그런)\s", text[sentence.start:sentence.end])
                            and len({h.key for h in following.items}) == 1
                            and following.end - sentence.end <= 100
                            and re.search(r"(?:역시|바로|바로\s*이|내가\s*입은)|(?:이거|이게)\s",
                                          text[following.start:following.end])):
                        # Cataphora: the next sentence names the garment of
                        # "이 ... 색감과 핏". Retain that sentence in the quote.
                        item, owner_end = following.items[0].key, following.end
                    if not self.has_catalog_pair(item, f.key):
                        continue
                    if f.key == "detail.graphic" and GRAPHIC_NOUN.fullmatch(text[f.start:f.end]):
                        # "그림" alone could be a separate picture or artwork.
                        local_owner = any(h.key == item and h.end <= f.start
                                          and re.fullmatch(r"\s*(?:의|에(?:는|도)?)(?:\s*(?:있는|들어간|그려진|새겨진))?\s*",
                                                           text[h.end:f.start]) for h in sentence.items)
                        follows_purchase = (previous and start <= previous.start
                                            and re.search(r"샀|구매|입었|착용", text[previous.start:previous.end])
                                            and re.search(r"(?:살\s*수|사(?:고|게|기로)|구매|고르|고를|골랐|입고)", text[f.end:sentence.end]))
                        if not (local_owner or follows_purchase):
                            continue
                    # Do not give a second, broad ID to the same concrete attribute.
                    if _summarizes_value(text, f, sentence, self.axes):
                        continue
                    if self.axes[f.key] == "form" and any(h.start <= f.start < f.end <= h.end for h in sentence.items):
                        continue
                    yield sentence, following, ch, f, scope, scopes, item, context, start, owner_end

    def scope_pairs(self, raw):
        """Document-level ontology gate, using the same local bindings as the opinion reader."""
        return {(item, f.key) for _, _, _, f, _, _, item, _, _, _ in self._mapped_features(raw)}

    def candidates(self, raw, spans):
        text = raw["text"]
        social = raw.get("record_type") in USER_TEXT_TYPES
        # Fail closed for normalized-text coordinates, rather than attaching a
        # model verdict to a different phrase in the original.
        for span in spans:
            a, b = span["start"], span["end"]
            if not 0 <= a < b <= len(text) or text[a:b] != span["text"]:
                raise ValueError("Sentiment span differs from original text")
        ordered_spans = sorted(spans, key=lambda s: s["start"])
        span_starts = [s["start"] for s in ordered_spans]
        results = {}
        for sentence, following, ch, f, scope, scopes, item, context, start, owner_end in self._mapped_features(raw):
            end = owner_end
            window = sentence
            # Keep a contiguous supporting follow-up only when no new
            # entity or attribute has entered it and its aspect fits.
            if following and not following.items and not following.features and following.end - f.end <= 95:
                window = Sentence(sentence.start, following.end, sentence.items, sentence.features)
            selection = ordered_spans[bisect_right(span_starts, sentence.start - 1):
                                      bisect_right(span_starts, window.end - 1)]
            opinion = self._opinion(text, window, f, item, selection, scope, scopes)
            if opinion.get("sentiment_end", 0) > end:
                end = window.end
            start, end = _trim(text, max(start, f.start - 160), min(end, f.end + 180))
            if opinion and not start <= opinion["sentiment_start"] < opinion["sentiment_end"] <= end:
                opinion = {}
            evidence = text[start:end]
            has_owner_context = bool(context) or start < sentence.start or owner_end > sentence.end
            direct = direct_opinion(text, sentence, f, item, has_owner_context) if social else None
            if not OPINION_WORD.search(evidence) and not opinion and not direct:
                continue
            if f.key in AXIS_TERMS and not direct:
                continue
            # Descriptions and long pinned comments often contain pure product
            # indexes. Neutral tagger noise on such nouns isn't an opinion.
            if raw.get("record_type") in {"video_description", "top_level_comment"} and not OPINION_WORD.search(evidence) and not direct:
                if re.search(r"https?://|(?:^|\n)\s*(?:\d{1,2}:\d\d|#|[•🔸])|\[\d+\s*colou?r", evidence, re.I):
                    continue
            if UNCERTAIN.search(evidence) or re.search(THIRD_PARTY, evidence) or SET_PRAISE.search(evidence) or QUOTED.search(evidence):
                opinion = {}
                direct = None
            if PRICE_PRAISE.search(opinion.get("sentiment_text", "")):
                opinion = {}
            if social and (PROMO.search(text) or NON_WEAR.search(evidence)):
                opinion, direct = {}, None
            key = (start, end, item, f.key)
            result = dict(item_id=item, item=self.labels[item], feature_id=f.key, feature=self.labels[f.key],
                          feature_axis=self.axes[f.key], feature_start=f.start, feature_end=f.end,
                          feature_scope=scope.key if scope and opinion else "",
                          text=evidence, start=start, end=end, context=context,
                          context_source="chapter_title" if context else "original",
                          chapter_start_seconds=int(ch["start_seconds"]) if ch else "",
                          sentiment="unlinked", aspect="", sentiment_text="", sentiment_start="", sentiment_end="")
            result.update(opinion)
            result["feature_level"] = "ontology_axis" if f.key in self.axis_rules else "ontology_value"
            result["ontology_relation"] = self.axis_rules[self.axes[f.key]]["relation"]
            if direct and start <= direct[0] < direct[1] <= end:
                a, b = direct
                result.update(direct_praise_text=text[a:b], direct_praise_start=a, direct_praise_end=b)
            if key not in results or (opinion and results[key]["sentiment"] == "unlinked"):
                results[key] = result
        return list(results.values())
