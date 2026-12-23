"""Route grounded opinions and open-ended model suggestions separately."""
import re

SOCIAL = {"post", "reply", "community_post", "top_level_comment"}
ACCEPTED = {"both_positive", "grounded_positive"}
NEAR_TIE_MARGIN = -0.5

# Open triage never supplies the missing garment/feature link. Keep it in the
# review queue only when an actual feature and evaluation can be inspected.
FEATURE = re.compile(
    r"핏|실루엣|기장|라인|넥라인|밑단|착용감|촉감|질감|원단|소재|색감|색상|컬러|배색|"
    r"색깔|무늬|패턴|워싱|디자인|디테일|보온|방한|방수|바람막|수납|포켓|주머니|안감|"
    r"소매|단추|카라|칼라|후드|지퍼|두께|무게|가[볍벼]|따[뜻듯]|포근|편안|부드[럽러]|"
    r"길이|도톰|탄탄|활용도|신축|통기|기모|커브드|스트라이프|레이어드|오버사이즈|"
    r"오버핏|광택|쫀쫀|마감|재질|와이드|슬림|코듀로이|실착|비율|비침|통풍|바스락|"
    r"[가-힣]{0,6}색(?:이|은|도|감|깔)|\b(?:fit|texture|fabric|cut|colour|color|lightweight)\b",
    re.I)
PRAISE = re.compile(
    r"좋|예[쁘쁜뻐쁨]|이[쁘쁜뻐쁨]|맘에|마음에|마음이|맘이|끌[리린려]|만족|"
    r"매력|근본|미쳤|미친|대박|최고|취향|고급|멋[있지져]|잘\s*(?:빠|어울|맞|잡|살|떨어)|"
    r"귀[엽여]|훌륭|편[하해한안]|부드[럽러]|가[볍벼]|따[뜻듯]|포근|보들|추천|탄탄|"
    r"사랑|감탄|활용도가?\s*높|장점|맘[에 ]*듦|\b(?:love|loving|beautiful|great|comfortable)\b", re.I)
ASK = re.compile(r"알\s*수|알려\s*(?:주|줘)|무엇|뭔가요|어떤가요|어떤지|가능한가|"
                 r"괜찮을까|무거울까|있을까요|인가요|일까요|정보\s*(?:좀|부탁)|구매처|품번|사이즈\s*문의")
OTHER = re.compile(r"(?:영상|룩북|콘텐츠|컨텐츠|코디|착장|조합|편집|채널|설명|꿀팁|시리즈|"
                   r"몸매|미모|얼굴|눈빛|분위기|사진|성대모사|언니|형님|형)"
                   r"(?:가|이|는|도|을|를|이야|가요)?\s*(?:정말|진짜|아주|너무|완전|참|넘|제일|늘|을|를|\s)*"
                   r"(?:좋|예[쁘뻐]|이[쁘뻐]|최고|멋|귀|감사|고맙|사랑|맘에|마음에)")
BODY = re.compile(r"(?:사이로|사이로\s*살짝|아래로)\s*보이는\s*(?:몸매|라인|골)|"
                  r"(?:외모|미모|몸매|골반|허벅지|다리|얼굴)\s*(?:라인)?(?:이|가|도)\s*(?:너무|진짜|정말|\s)*(?:예[쁘뻐]|이[쁘뻐]|좋)")
NEWS = re.compile(r"\[(?:HD)?포토\]|포토월|근황|차트.*1위|팬미팅|새\s*프로필|공항패션|포토콜|새\s*출발\s*예고")
MARKUP = re.compile(r"https?://\S+|(?<!\S)[#@]\S+")
CLAUSES = re.compile(r"[^.!?。！？\n]+[.!?。！？]*")
NEGATIVE = re.compile(r"안\s*(?:예[쁘뻐]|이[쁘뻐]|좋|어울)|별로|맘에\s*안|마음에\s*안|"
                      r"좋지\s*않|예쁘지\s*않|불편|싫[다어]|좋겠[다어]|좋을\s*것\s*같")


def triage_reason(text):
    clean = MARKUP.sub(" ", text)
    unanswered = False
    other_target = False
    for match in CLAUSES.finditer(clean):
        clause = match.group()
        if clause.rstrip().endswith(("?", "？")) or ASK.search(clause):
            unanswered = True
            continue
        if BODY.search(clause) or OTHER.search(clause):
            other_target = True
            continue
        if NEGATIVE.search(clause):
            continue
        feature = FEATURE.search(clause)
        if feature and PRAISE.search(clause):
            # Descriptions of weight/warmth/comfort can match both lexicons in
            # the exact same characters. That alone doesn't express approval.
            if any(m.span() != feature.span() for m in PRAISE.finditer(clause)):
                return "feature_opinion_without_resolved_target"
    if unanswered:
        return "information_or_question"
    if other_target:
        return "other_target_or_outfit"
    if NEWS.search(clean):
        return "news_or_caption"
    if not PRAISE.search(clean):
        return "no_evaluative_phrase"
    return "no_specific_feature_opinion"


def decide(unit, answer, margin, record_type):
    text = unit.get("text", "")
    linked = bool(unit.get("item_id") and unit.get("feature_id"))
    if not linked:
        reason = triage_reason(text)
        # Even on an admitted document, praise of a different, unidentified
        # feature cannot enter the catalogue review queue.
        return "no_mapped_pair", reason if answer == "Yes" else "no_kanana_support:" + reason
    polarity = unit.get("sentiment")
    social = record_type in SOCIAL
    direct = bool(unit.get("direct_praise_text"))
    if social and BODY.search(text) and not direct:
        return "no_feature_praise", "person_or_body"
    if answer == "Yes" and polarity == "positive":
        return "both_positive", "two_models_linked"
    if social and direct:
        if polarity in {"negative", "mixed"}:
            return "review", "polarity_conflict"
        if answer == "Yes" or (polarity == "positive" and margin >= NEAR_TIE_MARGIN):
            return "grounded_positive", "direct_phrase_and_kanana" if answer == "Yes" else "direct_phrase_and_positive_span_near_tie"
        return "review", "direct_phrase_model_disagreement"
    if answer == "Yes" or polarity in {"positive", "mixed"}:
        if social:
            reason = triage_reason(text)
            if reason != "feature_opinion_without_resolved_target":
                return "no_feature_praise", reason
        return "review", "pair_model_disagreement"
    return "no_agreement_on_praise", "no_model_agreement"
