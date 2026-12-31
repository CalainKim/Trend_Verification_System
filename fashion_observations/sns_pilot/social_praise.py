"""Explicit aspect–opinion relations in short Korean user posts and comments."""
import re


USER_TEXT_TYPES = {"post", "reply", "community_post", "top_level_comment"}

# Literal Korean names in the project's catalog guide and ontology definitions.
# The matcher has no authority to add axes: CandidateBuilder checks both
# ontology.json's axis_rules and the resolved garment module before emission.
AXIS_TERMS = {
    "fit": ("핏", r"맞음새|핏"), "color": ("색", r"색상|색감|컬러|색"),
    "length": ("기장", r"기장"), "material": ("섬유 소재", r"섬유\s*소재|소재|섬유"),
    "textile": ("원단·조직", r"원단|조직"), "detail": ("디테일", r"디테일"),
    "pattern": ("패턴", r"패턴|무늬"), "neck": ("목선", r"목선|목둘레"),
    "sleeve": ("소매", r"소매\s*길이"), "closure": ("여밈", r"여밈"),
    "fill_type": ("충전재", r"충전재"), "tuck": ("앞주름", r"앞주름"),
    "rise": ("밑위", r"밑위"), "leg_shape": ("다리 실루엣", r"다리\s*실루엣"),
}
TERM_PATTERNS = [(key, re.compile(r"(?<![가-힣A-Za-z])(?:" + word + ")"))
                 for key, (_, word) in AXIS_TERMS.items()]

COLOR_SUFFIX = re.compile(r"(?<![가-힣A-Za-z])([가-힣]{2,8})색(?=$|[^가-힣]|[이가은는도가을])")
ADVERBS = r"(?:(?:진짜|정말|너무|넘|엄청|아주|제일|특히|굉장히|참|딱|완전|상당히|역시|또|되게|은근|전체적으로|개)\s*)*"
POSITIVE = (r"(?:마[음맘]에\s*(?:들[어었고지잖며]|든[다데]|듭니)|맘에\s*(?:들[어었고]|든[다데]|듭니)"
            r"|좋(?:아|았|고|네|다|음|은|으|더|지|습니다|습니)|[예이][쁘쁜뻐뻤쁨뿌]|이쁩|예쁩"
            r"|근본|최고|미쳤|취향\s*저격|취저|매력|훌륭|고급스[럽러]|만족|마음에\s*쏙|잘\s*(?:빠[졌지]|나왔)"
            r"|(?:모에|취향|매력)\s*포인트|부드[럽러]|보들|편안[하해한]|편[하해한]|탄탄|쫀쫀|튼튼|부담\s*없|멋[있지진]|멋져|귀[엽여])")
OPINION = re.compile(r"\s*(?:(?:무늬|색상|컬러|원단|소재|기장|디테일|디자인)(?![가-힣]{2,})\s*)?"
                     r"(?:까지(?:도)?|이랑|은|는|이|가|도|을|를)?\s*" + ADVERBS + POSITIVE)
NEGATIVE_END = re.compile(r"지\s*않|지\s*못|진\s*않|좋긴\s*(?:개뿔|뭐)|좋은\s*줄|[예이][쁘뻐]기는\s*커녕|"
                          r"(?:아닌|아니라|별로)|(?:으면|다면|했으면)|좋겠|좋은\s*(?:게|점이?)\s*(?:하나도\s*)?없|"
                          r"(?:라|다)[고며]\s*(?:누가|들|하더|했대)")
NON_WEAR = re.compile(r"날씨|기온|햇살|햇빛|일상|미소|웃음|인형옷|몸매|바디\s*라인|각선미|다리\s*라인|"
                      r"골반|가슴골|사이로\s*보이는|(?:사진|영상|화면|조명|포장)(?:의|이|은|는)?\s*(?:색감|분위기|디자인)|"
                      r"피규어|만화|코믹스|캐릭터|브랜드명|드로우\s*핏")
PROMO = re.compile(r"(?:판매\s*(?:중|합니다)|예약\s*(?:시작|판매)|공구\s*(?:중|진행)|홍보|"
                   r"구매\s*링크|프로필\s*링크|할인\s*코드|미공개\s*영상|채널\s*구독|#\s*(?:협찬|광고))")
COORDINATE = re.compile(r"\s*(?:색감|색상|컬러|기장|무늬|소재|원단|디테일)?\s*(?:이?랑|와|과|하고|및|·)\s*")
COLOR_ACCENT = re.compile(r"(?:을|를)\s*(?:매치|더|조합|배치|레이어드)[가-힣 ]{0,12}?"
                          r"(?:딱\s*)?(?:컬러\s*)?포인트(?:를|가|로)?\s*(?:주고|줘서|되어|돼서|살아)?\s*"
                          + ADVERBS + POSITIVE)
POSITIVE_MODIFIER = re.compile(r"(?:마음에\s*드는|맘에\s*드는|예쁜|이쁜|아름다운|멋진|"
                               r"매력\s*(?:있는|넘치는)|감칠맛(?:이|이\s*정말)?\s*(?:나는|넘치는|폭발하는))\s*$")


def axis_mentions(view):
    for key, pattern in TERM_PATTERNS:
        for match in pattern.finditer(view):
            # Do not read 색다른, 핏줄 or a maker's name as a garment aspect.
            tail = view[match.end():]
            if not re.match(r"[가-힣A-Za-z]", tail) or re.match(
                    r"^(?:[이가은는도를을의만]|까지|감이)", tail):
                yield match.start(), match.end(), key


def direct_opinion(text, sentence, feature, item_id, contextual_item=False):
    """Return literal positive evidence only for a local target and affirmative predicate."""
    clause = text[sentence.start:sentence.end]
    local = feature.start - sentence.start
    before = clause[:local]
    after = text[feature.end:sentence.end]
    if NON_WEAR.search(clause) or PROMO.search(text) or re.search(r"(?:조합|코디|착장)(?:이|가|는|도)\s*[^.!?]{0,22}$", before):
        return None
    if re.search(r"(?:별로|안|못|않|어떤)\s*$", before):
        return None
    items = [h for h in sentence.items if h.key == item_id]
    if not items and not contextual_item:
        return None
    # Switching subjects between item and aspect invalidates the anchor.
    if items:
        anchor = min(items, key=lambda h: max(0, feature.start-h.end, h.start-feature.end))
        if anchor.start < feature.start:
            gap = text[anchor.end:feature.start]
            if re.search(r"지만|반면|대신|보다|말고|그런데|(?:친구|사람|영상|모델|얼굴|언니)(?:가|는|의|이)", gap):
                return None
    surface = text[feature.start:feature.end]
    match = OPINION.match(after)
    end = feature.end + match.end() if match else None
    start = feature.start
    # In coordinated attributes the last attribute carries the predicate.
    if end is None:
        for sibling in sentence.features:
            if sibling.start <= feature.end or not COORDINATE.fullmatch(text[feature.end:sibling.start]):
                continue
            tail = OPINION.match(text[sibling.end:sentence.end])
            if tail:
                end = sibling.end + tail.end()
                break
    if end is None and feature.key.startswith("color."):
        # Named color placed on the garment as the point of an outfit.
        for head in items:
            if head.start >= feature.end and not text[feature.end:head.start].strip():
                effect = COLOR_ACCENT.match(text[head.end:sentence.end])
                if effect:
                    end = head.end + effect.end()
                    break
        release = re.match(r"\s*(?:이|가|로)?\s*(?:나와서|나오니|들어가서)\s*" + ADVERBS + POSITIVE, after)
        if release:
            end = feature.end + release.end()
    if end is None:
        modifier = POSITIVE_MODIFIER.search(before)
        # An adjective immediately before the property noun evaluates that
        # property only when the noun closes its phrase, not "예쁜 블랙 코트".
        if modifier and re.match(r"(?:이[라네지]|[이가은는을를](?:\s|$)|[.!?~]|$)", after):
            if not re.search(r"(?:안|못|별로)\s*$", before[:modifier.start()]):
                start, end = sentence.start + modifier.start(), feature.end
    reasons = {"fit": r"넉넉(?:해|해서)|슬림(?:해|해서)",
               "color": r"차분(?:해|해서)|화사(?:해|해서)|쨍(?:해|해서)",
               "textile": r"탄탄(?:해|해서)|부드러워서",
               "outerwear.detail.pocket": r"깊(?:어서|고)|큼직(?:해|해서)"}
    if end is None and feature.key in reasons:
        causal = re.match(r"\s*(?:이|가|도|은|는)?\s*" + ADVERBS + r"(?:" + reasons[feature.key] + r")\s*"
                          + ADVERBS + POSITIVE, after)
        if causal:
            end = feature.end + causal.end()
    if not end and feature.key == "outerwear.function.lightweight" and re.match(r"가[볍벼]", surface):
        marker = re.match(r"(?:고|서)?\s*(?:패딩|코트|재킷|자켓)?(?:은|는|이|가)?\s*(?:입기|입으니|입어서|입을\s*때)?\s*"
                          + ADVERBS + r"(?:좋|편[해하]|만족|강추)", after)
        if marker:
            end = feature.end + marker.end()
    if end is None or NEGATIVE_END.search(text[feature.start:min(sentence.end, end+10)]):
        return None
    # Include the rest of the Korean finite verb (e.g. '예쁘네요', not '예쁘').
    suffix = re.match(r"[가-힣]*", text[end:sentence.end])
    end += len(suffix[0]) if suffix else 0
    return start, end
