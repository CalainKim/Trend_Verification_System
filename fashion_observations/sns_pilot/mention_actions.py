"""Ground Korean actions and evaluations in one author's segment using half-open spans.

Explicit constructions take precedence. A caller-supplied LocalReader can propose
a reading of a remaining single-target clause. Such proposals are never counted
without an independent lexical witness. Omit the model for the deterministic pass.
"""

import re


AD = r"\[광고\]|#광고|유료\s*광고|협찬(?:받|을 받)|파트너스\s*활동|수수료를\s*받|구매\s*링크|판매\s*중|주문\s*링크|(?:구매|주문)\s*하세요|지금\s*만나\s*보세요|전\s*상품\s*할인|쿠폰\s*코드|공식\s*스토어에서\s*확인"
GUIDE = r"코디\s*(?:팁|제안|추천|→)|고르는\s*법|입는\s*(?:\d+가지\s*)?방법|비율\s*잡는\s*법|구매\s*체크리스트"
SPEAKER = r"(?:친구|엄마|동생|언니|누나|형|오빠|상대|다른\s*사람|작성자)(?:가|이|는|은)"
THIRD_PARTY = SPEAKER+r".{0,70}(?:대요|대\b|다고|더라)|(?:좋다고|싫다고|예쁘다고|별로라고)\s*(?:들었|하더|했대|하던)|(?:예쁘|좋|싫|별로|편하)(?:었|았|했)?(?:다|라)?대(?:요|더라)?\s*$"
NON_FASHION = r"뜨개\s*도안|테스트니팅|도안대로|실제\s*도안|사진.{0,14}도안|도안.{0,14}사진"
WEAR_PLAN = r"(?:껴?입|걸[치칠]|신|매|두르|착용[할하])\s*(?:을\s*예정|을\s*계획|으려(?:고)?|어야겠|을\s*거(?:야|예|에)|기로\s*했|을래|을\s*생각|을지도|어\s*볼까|을\s*수도|게\s*될)|꺼내야겠"
WEAR = r"(?:입었|입고\s*(?:나왔|갔|출근)|입고\s*있|입었다|잘\s*입(?:음|어|고|는)|신었|착용했)"
STOCK = r"재고.{0,7}(?:있|없|남|언제)|재입고.{0,12}(?:되|언제|하나요|예정|될)|품절(?:인가요|일까|됐나요)"
REQUEST = (r"어디\s*(?:거|꺼|서\s*사)|어디서.{0,9}(?:사|구매)|"
           r"(?:살|구할|파는)\s*(?:곳|데|매장|사이트)\s*(?:(?:이|가|을|를)\s*)?(?:있(?:나요|을까)|아시|알려|어디)|"
           r"추천\s*(?:해\s*주|해\s*줄|부탁|좀)|없(?:나요|을까요)|구하(?:고\s*있|는\s*중)|"
           r"찾(?:아요|고\s*있|습니다)|알려\s*(?:주세요|주실)")
NAME = r"뭐라고\s*(?:하지|해|부르)|뭐라(?:고)?\s*부르|(?:명칭|이름).{0,7}(?:뭐|아시|알려|궁금)"
SEEK = rf"{NAME}|{REQUEST}|없(?:나\b|을까\b)|찾는다|갖고\s*싶|사고\s*싶|골라\s*사|고르는\s*기준"
NOT_AUTHOR_REQUEST = r"(?:소비자|고객|구독자|사람들)(?:들이?|가|이|는|은)[^.!?]{0,25}(?:찾|구하|추천)|(?:누가|대체\s*누가)\s*이런.{0,20}(?:사겠|사냐|찾겠|원하겠)|누가\s*추천해\s*주겠|추천해\s*주겠(?:냐|어요)"
BUY = r"샀|구매했|주문했|결제했|구입했|사버렸"
CONSIDER = r"살지\s*말지|살까\s*말까|사야\s*할까|(?:가격|택).{0,20}통장|주문.{0,8}해야지"
NEG = r"(?:안\s*(?:좋|예[쁘뻐쁜뻤]|이[쁘뻐쁜뻤]|편[하해]|어울)|(?:좋아하|좋|예쁘|편하|따뜻하|만족스럽)지(?:는|도|가)?\s*않|못\s*입|싫|별로|불편|답답|까슬|따가|후회|괜히\s*입|안\s*(?:돌아오|펴지|펴져)|피하(?:고|는)|비추)"
POS = r"(?:좋아(?:하|해|요|서|함|했|\b)|좋(?:다|네|았|음|습니다|고)|맘에\s*[든들]|마음에\s*[든들]|예쁘|예뻐|이쁘|이뻐|귀엽|귀여|편하|편해|따뜻해|만족|딱(?:이|인)|잘\s*어울)"
HEAT = r"(?:더워|더웠|덥(?:다|네|더라|지|\s*$))"
AVOID = r"못\s*입|안\s*입(?:어|음|는|겠)|피하(?:고|는)|절대\s*안\s*사"
COMBO = r"조합|(?:같이|함께|겹쳐)\s*(?:입|신|쓰)|어울리|어울려|매치|코디"
FEATURE = re.compile(
    r"목\s*(?:이|을)?\s*안\s*조(?:이[는지]?|여)|목\s*(?:이|을)?\s*(?:너무\s*)?(?:조여|답답)|"
    r"(?:잘\s*)?안\s*(?:돌아오|펴지|펴져)|(?:부드러운|까슬한|따가운)\s*(?:소재|원단)|"
    r"실루엣|통이\s*(?:좁은|넓은)|(?:얇고|얇은|두꺼운)|보온성|착용감|(?:핏|무늬|원단|소재|색감)(?=[이가을를])"
)
REFERENCE = re.compile(r"(?:이런|저런|그런|이|저|그)\s*(?:제품|상품|거|것)")
SPLIT = re.compile(
    r"[.!?！？。\n]+|(?:지만|반면에?|그런데|하지만)\s+|"
    r"(?<=좋고)\s+|(?<=예쁘고)\s+|(?<=싫고)\s+|(?<=좋아하고)\s+|"
    r"(?<=싫어하고)\s+|(?<=좋아했고)\s+|(?<=괜찮고)\s+|[,，]\s*(?=(?:나는|저는|난|전|내가|제가)\s)"
)
QUOTED = re.compile(r'“[^”]*”|‘[^’]*’|「[^」]*」|『[^』]*』|"[^"]*"|\'[^\']*\'')
POLARITY_CHOICES = {
    "직접 긍정": "작성자가 바로 이 대상을 긍정적으로 평가한다",
    "직접 부정": "작성자가 바로 이 대상을 부정적으로 평가한다",
    "단순 언급": "다른 대상이나 사실을 설명하고 평가를 드러내지 않는다",
    "판단 보류": "평가 주체나 대상 또는 근거가 불명확하다",
}


def _resolved(target):
    return "resolved" if target.get("item_id") or target.get("attributes") else "unmapped"


def judge_segment(text, mentions, *, model=None):
    """Return source-local events. An empty target list records an unresolved referent."""
    if not text.strip():
        return []
    mentions = sorted(mentions, key=lambda m: (m["start"], m["end"]))
    events = []

    def emit(lo, hi, targets, action, *, scope=None, polarity="neutral", role="target",
             actor="author", subtype="", evaluation="none", feature=None, attribute_ids=(),
             attribute_mentions=(), combination_attributes=(), condition="", method="rule", eligible=False):
        while lo < hi and text[lo].isspace():
            lo += 1
        while hi > lo and text[hi-1].isspace():
            hi -= 1
        if not scope:
            scope = "attribute" if len(targets) == 1 and targets[0].get("kind") == "attribute" else "item"
        resolution = ("unknown" if scope == "unknown" or not targets else
                      "resolved" if all(_resolved(m) == "resolved" for m in targets) else "unmapped")
        record = dict(action=action, subtype=subtype, target_ids=[m["id"] for m in targets],
                      event_group=f"{lo}.{hi}.{action}.{role}",
                      scope=scope, resolution=resolution, actor=actor, role=role,
                      polarity=polarity, evaluation_status=evaluation, evidence=text[lo:hi],
                      start=lo, end=hi, condition=condition, method=method,
                      eligible=bool(eligible and resolution == "resolved" and actor == "author"),
                      attribute_mention_ids=[m["id"] for m in attribute_mentions],
                      combination_attribute_ids=list(dict.fromkeys(combination_attributes)),
                      eligible_attribute_ids=list(dict.fromkeys(attribute_ids)))
        if feature:
            start, end = feature
            record.update(feature_evidence=text[start:end], feature_start=start, feature_end=end)
        events.append(record)

    def per_target(lo, hi, targets, action, **kwargs):
        for target in targets:
            emit(lo, hi, [target], action, **kwargs)

    # An unverified novel noun stays visible for vocabulary review, without
    # inheriting the nearby garment's action.
    for mention in mentions:
        if mention.get("kind") == "candidate":
            emit(mention["start"], mention["end"], [mention], "mention", scope="unknown",
                 role="unverified_candidate", polarity="unclear", evaluation="unclear")
    mentions = [m for m in mentions if m.get("kind") != "candidate"]

    # A disclosed ad or styling guide may disclose its nature only at the end.
    if re.search(AD, text, re.I):
        per_target(0, len(text), mentions, "advertise", actor="seller")
        return events
    if re.match(r"\s*(?:RT\s+@|RP\s+@|\[재게시\])", text, re.I):
        per_target(0, len(text), mentions, "repost", actor="third_party")
        return events
    if re.search(GUIDE, text):
        per_target(0, len(text), mentions, "style", subtype="guide")
        return events

    # Quoted speech can include sentence endings or internal punctuation. Keep
    # ordinary quoted product names (e.g. “울 코트”가 좋다) in the author's clause.
    quotations = []
    for quote in QUOTED.finditer(text):
        before = re.split(r"[.!?。！？\n]", text[:quote.start()])[-1]
        after = text[quote.end():quote.end()+40]
        speech_tag = re.match(r"\s*(?:라(?:고)?|라고|고|이라(?:고)?)(?:\s|했|하|말|썼|쓴)", after)
        external = bool(re.search(SPEAKER, before) or re.match(r"\s*(?:라(?:고)?|고)\s*"+SPEAKER, after))
        if not external and not speech_tag:
            continue
        if not external and re.search(r"(?:나는|저는|내가|제가|난)\s*$", before):
            continue
        quoted_targets = [m for m in mentions if quote.start() <= m["start"] and m["end"] <= quote.end()]
        per_target(quote.start(), quote.end(), quoted_targets, "mention", role="reported",
                   actor="third_party" if external else "unknown")
        quotations.append(quote.span())
    boundaries = sorted(quotations + [m.span() for m in SPLIT.finditer(text)
                                      if not any(a <= m.start() < b for a, b in quotations)])
    lo = 0
    for hi, next_lo in boundaries + [(len(text), len(text))]:
        clause = text[lo:hi]
        targets = [m for m in mentions if lo <= m["start"] and m["end"] <= hi]
        _read_clause(text, lo, hi, clause, targets, emit, per_target, model)
        lo = next_lo
    return events


def _read_clause(text, lo, hi, clause, targets, emit, per_target, model):
    if not clause.strip():
        return
    if re.search(NOT_AUTHOR_REQUEST, clause):
        per_target(lo, hi, targets, "mention", role="reported", actor="third_party")
        return
    if re.search(NON_FASHION, clause) or re.search(THIRD_PARTY, clause):
        is_reported = bool(re.search(THIRD_PARTY, clause))
        per_target(lo, hi, targets, "mention", role="reported" if is_reported else "other_context",
                   actor="third_party" if is_reported else "author")
        return

    # 'A 말고 B' relates two different targets. The exclusion alone is not dislike.
    excluding = re.search(r"\s*(?:말고|제외하고|빼고)", clause)
    if excluding:
        boundary = lo + excluding.start()
        excluded = [m for m in targets if m["end"] <= boundary]
        per_target(lo, lo+excluding.end(), excluded, "compare", role="excluded")
        lo += excluding.end()
        clause = text[lo:hi]
        targets = [m for m in targets if m["start"] >= lo]

    name = re.search(NAME, clause)
    stock = re.search(STOCK, clause)
    if name or stock:
        references = [m for m in targets if m.get("kind") == "reference" and REFERENCE.search(m["surface"])]
        unknown = not targets or len(references) == len(targets)
        emit(lo, hi, references if unknown else targets, "seek", scope="unknown" if unknown else "item",
             subtype="name_inquiry" if name else "stock_inquiry", eligible=bool(stock and not unknown))
        return
    if not targets:
        if re.search(REQUEST, clause):
            emit(lo, hi, [], "seek", scope="unknown", subtype="product_inquiry")
        return

    # Comparison objects do not inherit the main object's predicate.
    comparison = [m for m in targets if re.match(r"(?:\s*제품)?\s*(?:처럼|같은\s*경우|와\s*달리|과\s*달리|보다)", text[m["end"]:hi])]
    if comparison:
        per_target(lo, hi, comparison, "compare", role="comparison")
        targets = [m for m in targets if m not in comparison]
        if re.search(r"(?:감싸|덮어)\s*주?잖아|같은\s*경우에", clause):
            per_target(lo, hi, targets, "compare", role="comparison")
            return
    if not targets:
        if re.search(REQUEST, clause):
            emit(lo, hi, [], "seek", scope="unknown", subtype="product_inquiry")
        return
    if re.search(WEAR_PLAN, clause):
        per_target(lo, hi, targets, "wear_plan", subtype="planned_wear")
        return
    if re.search(r"(?:싫|나쁘)지(?:는|도|가)?\s*않|(?:좋|예[쁘쁜]|예[쁠쁜]|이[쁘쁜]).{0,9}(?:모르겠|모른다)|(?:좋|예쁘|편)[을은한]?\s*(?:까요|까\b|지\s*궁금)", clause):
        per_target(lo, hi, targets, "mention", polarity="unclear", evaluation="unclear")
        return

    # Discomfort may refer to a different named item than a preceding inquiry.
    avoid = re.search(AVOID, clause)
    negative = re.search(NEG, clause)
    positive = re.search(POS, clause)
    heat = re.search(HEAT, clause)
    if heat and (re.search(r"(?:입|걸치|착용|신)(?:으면|어서|고|으니|었|는)|몸통.{0,8}열", clause)
                 or any(re.match(r"(?:은|는|이|가)\s*(?:너무\s*)?(?:더워|덥)", text[m["end"]:hi]) for m in targets)):
        negative = negative or heat
    else:
        heat = None
    seek = re.search(SEEK, clause)
    feature = FEATURE.search(clause)
    feature_span = (lo+feature.start(), lo+feature.end()) if feature else None

    if re.search(COMBO, clause) and (positive or negative):
        composite = []
        combination = re.search(r"조합|매치", clause)
        if len(targets) == 1 and combination:
            named = targets[0].get("attributes", [])
            # An explicit feature combination on a single garment can name two
            # axes in the proposition. Do not project a singleton vote from it.
            tail = text[targets[0]["end"]:lo+combination.start()]
            only_features = re.fullmatch(
                r"(?:\s|의|은|는|이|두|가지|그|특징|요소|색상?|컬러|소재|패턴|무늬|넥라인|디자인|핏|원단|[과와랑·+])*", tail)
            if only_features and targets[0]["end"] <= lo+combination.start() and len({a["id"] for a in named}) == 2:
                composite = [a["id"] for a in named]
        emit(lo, hi, targets, "evaluate", scope="combination",
             polarity="negative" if negative else "positive", evaluation="expressed",
             subtype="attribute_combination" if composite else "outfit",
             combination_attributes=composite, eligible=len(targets) >= 2 or bool(composite))
        return
    if re.search(r"(?:구매|주문|구입)\s*할\s*(?:예정|계획|수도)|살\s*(?:예정|계획)", clause):
        per_target(lo, hi, targets, "purchase", subtype="planned")
        return
    if re.search(BUY, clause) and not seek:
        per_target(lo, hi, targets, "purchase", subtype="completed")
        return
    if re.search(CONSIDER, clause) and not seek:
        per_target(lo, hi, targets, "seek", subtype="purchase_consideration")
        return

    if seek or negative or positive or avoid:
        predicate = seek or avoid or negative or positive
        preceding = [m for m in targets if m["end"] <= lo+predicate.start()]
        if len(targets) == 1:
            target = targets[0]
        elif preceding:
            target = preceding[-1]
        else:
            # A preposed predicate with multiple candidates has no reliable head.
            per_target(lo, hi, targets, "mention", polarity="unclear", evaluation="unclear")
            return
        # '회색 울 코트의 울 소재가 좋아': the focus has a separate mention of
        # its own and a grammatically explicit garment owner. Preserve both.
        attribute_mentions = []
        if target.get("kind") == "attribute":
            owners = [m for m in preceding if m.get("kind") == "garment" and m["end"] <= target["start"]
                      and re.fullmatch(r"\s*의\s*", text[m["end"]:target["start"]])]
            if owners:
                attribute_mentions = [target]
                target = owners[-1]
        others = [m for m in targets if m is not target and m not in attribute_mentions]
        per_target(lo, hi, others, "mention")
        unknown = target.get("kind") == "reference" and REFERENCE.search(target["surface"])
        attrs = target.get("attributes", [])
        scope = ("unknown" if unknown else "attribute" if feature or attribute_mentions or
                 target.get("kind") == "attribute" else "item")
        # Only the named attribute gets a canonical vote. For example '목 안 조이는'
        # witnesses comfort and cannot support a vote for a high neckline.
        active_attrs = [a["id"] for m in attribute_mentions for a in m.get("attributes", [])]
        if scope == "attribute":
            for attr in attrs:
                if (feature_span and attr.get("start", -1) >= feature_span[0]
                        and attr.get("end", hi+1) <= feature_span[1]):
                    active_attrs.append(attr["id"])
                elif feature_span and feature.group() in {"소재", "원단", "무늬", "핏", "색감"} and attr.get("surface"):
                    # A second explicit witness in the predicate, e.g. '울 코트의 울 소재가'.
                    witness = re.search(re.escape(attr["surface"])+r"\s*$", text[lo:feature_span[0]])
                    if witness:
                        active_attrs.append(attr["id"])
                        feature_span = (lo+witness.start(), feature_span[1])
                elif not feature and target.get("kind") == "attribute":
                    active_attrs.append(attr["id"])
        condition = ""
        if avoid or heat:
            reason = re.search(r"(?:몸통.{0,12}?열.{0,8}?(?:아서|어서)|(?:입|착용하)(?:으면|니[까]?|었더니)|더워서|추워서|답답해서|따가워서)", clause)
            condition = reason.group() if reason else ""
        action = "seek" if seek else "avoid" if avoid else "evaluate"
        # A question can specify desired criteria while being affectively neutral.
        polarity = "neutral" if seek else "negative" if negative or avoid else "positive"
        emit(lo, hi, [target], action, scope=scope, polarity=polarity,
             evaluation="none" if seek else "expressed", feature=feature_span,
             attribute_ids=active_attrs, attribute_mentions=attribute_mentions, condition=condition, eligible=True)
        return

    if re.search(WEAR, clause):
        per_target(lo, hi, targets, "wear")
        return
    if model is None or len(targets) != 1 or targets[0].get("kind") == "reference":
        per_target(lo, hi, targets, "mention", polarity="unclear", evaluation="unclear")
        return
    target = targets[0]
    state = "글쓴이의 문장: " + clause.strip() + "\n판독 대상: " + target["surface"]
    scores = model.choose(state, "글쓴이가 이 대상 자체를 평가하는가?", POLARITY_CHOICES)
    ranked = sorted(scores.items(), key=lambda v: v[1], reverse=True)
    # An uncalibrated margin controls abstention only. Model-only events remain ineligible.
    winner = ranked[0][0] if len(ranked) >= 2 and ranked[0][1]-ranked[1][1] >= 0.15 else "판단 보류"
    polarity = {"직접 긍정": "positive", "직접 부정": "negative", "단순 언급": "neutral"}.get(winner, "unclear")
    expressed = polarity in ("positive", "negative")
    emit(lo, hi, [target], "evaluate" if expressed else "mention", polarity=polarity,
         evaluation="expressed" if expressed else "none" if polarity == "neutral" else "unclear",
         method="model_proposal")
