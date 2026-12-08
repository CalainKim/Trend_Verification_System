"""Resolve clothing and attribute spellings to ontology IDs at their original offsets."""
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from common import ITEMS, VOCAB, features
from word_bounds import whole_form, word_char

MASK = re.compile(r"https?://\S+|(?<!\w)@[\w.]+")
CLAUSE = re.compile(r"[^\r\n.!?。！？,，;；]+")


def normalized(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def compact(text):
    """Keep original offsets even when a spelling contains extra spaces."""
    chars, offsets = [], []
    for i, char in enumerate(text):
        for converted in unicodedata.normalize("NFKC", char).casefold():
            if not converted.isspace():
                chars.append(converted)
                offsets.append(i)
    return "".join(chars), offsets


@lru_cache(maxsize=1)
def compound_spellings():
    return {normalized(spelling): (key, entry["requires_items"][0], len(normalized(spelling.split()[0])))
            for key, entry in VOCAB.items() for spelling in entry.get("item_compounds", [])}


def garment_part(surface):
    """Split only explicitly registered feature/garment spellings, at source offsets."""
    form = normalized(surface)
    rule = compound_spellings().get(form)
    if rule:
        feature, item, split = rule
        _, offsets = compact(surface)
        return feature, item, offsets[split-1] + 1, offsets[split]


@lru_cache(maxsize=1)
def lexicons():
    attributes, items = defaultdict(set), defaultdict(set)
    for key, entry in VOCAB.items():
        if entry["axis"] in ("color", "color_effect"):
            continue
        target = items if entry["axis"] == "item" else attributes
        names = [entry["label"], *entry.get("aliases", [])]
        names += [rule["tag"] for rule in entry.get("compound_hashtag_rules", [])]
        for name in names:
            form = normalized(name)
            if form:
                target[form].add(key)
    # Generic garment nouns are context, never new attribute values.
    for form in ("바지", "팬츠", "pants", "trousers"):
        items[form].add("trousers.trousers")
    for form in ("긴소매 티", "반소매 티"):
        items[normalized(form)].add("tops.tshirt")
    def compile_forms(forms):
        return re.compile("|".join(re.escape(s) for s in sorted(forms, key=lambda s: (-len(s), s))))
    return attributes, compile_forms(attributes), items, compile_forms(items)


def boundary(text, start, end, form):
    before, after = text[start - 1:start] if start else "", text[end:]
    if before and (before.isalnum() or before == "_"):
        return False
    if not after or not after[0].isalnum():
        # Avoid common non-fashion senses of short Korean words.
        if form == "체크" and re.match(r"\s*(?:부탁|해|하|했|할|바랍)", after):
            return False
        if form == "무지" and re.match(r"\s*(?:좋|예|이쁘|많|잘|편)", after):
            return False
        return True
    if form[-1].isascii():
        return not after[0].isascii()
    if form == "체크" and re.match(r"(?:하|해|했|할|합)", after):
        return False
    particles = r"(?:이|가|은|는|을|를|의|에|와|과|도|만|로|으로|인데|이라|인|임|입니다|였|보다|처럼|하고|라서|라|네|죠)"
    garments = r"(?:셔츠|티셔츠|티|팬츠|바지|진|데님|자켓|재킷|코트|니트|소재|원단|조직|무늬|패턴|혼방|소매|핏|기장)"
    return bool(re.match(particles + "|" + garments, after))


def tokens(text, forms, pattern, relaxed=False):
    value, offsets = compact(text)
    for match in pattern.finditer(value):
        start, end = offsets[match.start()], offsets[match.end() - 1] + 1
        if match[0] in compound_spellings():
            valid = whole_form(text, start, end)
        elif relaxed:
            # Short material names also end ordinary words such as 거울 and 화면.
            # Registered longer spellings (e.g. 메리노울) match in their own right.
            if (len(match[0]) == 1 and start and word_char(text[start - 1])
                    and any(key.startswith("material.") for key in forms[match[0]])):
                continue
            valid = boundary(text[start:], 0, end-start, match[0]) or re.match(r'(?:다(?:\s|$)|라고|래요|였다|였어)', text[end:])
        else:
            valid = boundary(text, start, end, match[0])
        if valid:
            yield forms[match[0]], start, end


def matches(text, forms, pattern):
    for ids, start, end in tokens(text, forms, pattern):
        yield ids, text[start:end], start, end


def garment_terms(text, relaxed=False):
    attrs, attr_pattern, items, item_pattern = lexicons()
    clean = MASK.sub(lambda m: " " * len(m[0]), text)
    clothes = [(ids, text[a:b], a, b) for ids, a, b in tokens(clean, items, item_pattern, relaxed)]
    details = []
    for ids, a, b in tokens(clean, attrs, attr_pattern, relaxed):
        parts = garment_part(text[a:b])
        if parts and parts[0] in ids:
            feature, item, end, start = parts
            clothes = [row for row in clothes if not (a <= row[2] and row[3] <= b)]
            clothes.append(({item}, text[a+start:b], a+start, b))
            details.append(({feature}, text[a:a+end], a, a+end))
        else:
            details.append((ids, text[a:b], a, b))
    return sorted(clothes, key=lambda row: row[2]), details


@lru_cache(maxsize=None)
def applicable(item):
    return set(features(item))


def extract(text, anchor):
    """Return exact source clauses, including neutral and negative mentions."""
    # Preserve all offsets and source spelling. URL/handle words are not evidence.
    cleaned = MASK.sub(lambda m: " " * len(m[0]), text)
    found = {}
    for clause in CLAUSE.finditer(cleaned):
        quote = text[clause.start():clause.end()].strip()
        masked = clause[0].strip()
        clothes, details = garment_terms(masked)
        item_ids = set()
        for ids, _, _, _ in clothes:
            item_ids.update(ids)
        groups = {key.partition(".")[0] for key in item_ids}
        if len(groups) > 1:
            # A clause naming several garment groups cannot safely attach a detail.
            continue
        if len(item_ids) == 1:
            item = next(iter(item_ids))
            # Preserve the known specific item when the text only says "pants".
            if item == "trousers.trousers" and anchor.startswith("trousers."):
                item = anchor
        elif item_ids:
            item = anchor if anchor in item_ids else ""
        else:
            item = anchor
        if item not in ITEMS:
            continue
        for ids, term, _, _ in details:
            allowed = ids & applicable(item)
            if len(allowed) == 1:
                key = next(iter(allowed))
                found.setdefault((item, key), dict(item_id=item, feature_id=key, term=term, quote=quote))
    return list(found.values())


# A direction is assigned only when an evaluation follows the named target.
# An unanswered question or an opinion about delivery, colour or another garment stays a mention.
SEGMENT = re.compile(r"[^.!?。！？\n,，;；]+[?？]?")
SWITCH = re.compile(r"(?:지만|반면에?|근데|그런데)\s*|(?<=는데)\s+(?=[가-힣]+(?:은|는|이|가)\s)")
LEAD = re.compile(r"^\s*(?:(?:핏|디테일|패턴|무늬|짜임|라인|원단|기장|부분|소재|자체)(?![가-힣]{3}))?\s*(?:이랑|이라서|이라|라서|자체가|쪽이|이|가|도|은|는|을|를|만|라)?\s*(?:(?:제일|특히|진짜|너무|엄청|개인적으로|은근히|생각보다|완전|정말|넘|좀|딱|약간|되게|꽤|살짝|내|제|개)\s*){0,4}")
POSITIVE = re.compile(r"(?:[예이](?:쁘|뻐|쁨|쁜|뻤)|좋[다더네았아은음고습]|(?:마음|맘)에\s*(?:들|드|든|듦|듭니다|쏙)|편[하해안했함]|취향(?:저격|이|임)|취저|만족|귀[엽여]|잘\s*빠|멋[지있]|포근|깔끔[하해함]|부드[럽러]|탄탄[하해함]|실용적)")
NEGATIVE = re.compile(r"(?:별[로루]|불편|불호|비추|싫|구리|구려|구림|아쉽|아쉬|답답|거슬|거친|까슬|실망|촌스|(?:마음|맘)에\s*안\s*(?:들|듭니다)|안\s*(?:예|이쁘|좋|편|어울)|못\s*생|부담[스되]|아프|아파|따가[워웠])")
HYPOTHETICAL = re.compile(r"좋아하(?:는|시|면)|좋겠|예쁘겠|좋을까|좋을지|예쁠까|[가-힣]면\s*좋")
NEGATED = re.compile(r"^.{0,12}?(?:지(?:는|도)?\s*않|진\s*않|지는?\s*못|다는\s*생각은?\s*안|지\s*않)")

def direction(tail):
    tail = LEAD.sub("",tail,count=1)
    tail=re.sub(r"^(?:은근해서|은은해서|깔끔해서|편해서)\s*","",tail)
    if ("?" in tail or "？" in tail or HYPOTHETICAL.match(tail) or
        re.search(r"^.{0,16}(?:[다라]면|더라도|않나[요싶]|않을까|않을지|느낌이\s*(?:전혀\s*)?없|진\s*않나|어울려도)",tail)):
        return "mention"
    if NEGATIVE.match(tail):
        return "mention" if NEGATED.match(tail) else "negative"
    if POSITIVE.match(tail) or tail.strip()=="좋":
        return "negative" if NEGATED.match(tail) else "positive"
    if re.match(r"^(?:이?여서|이라서|이라|이어서|해서)\s*(?:아쉽|별로|불편)",tail):
        return "negative"
    return "mention"

@lru_cache(maxsize=8192)
def embedded_item(term):
    word=normalized(term).lstrip("#")
    items=lexicons()[2]
    suffixes=[s for s in items if len(s)>=2 and len(word)>len(s) and word.endswith(s)]
    if suffixes:
        matches_=items[max(suffixes,key=len)]
        if len(matches_)==1:return next(iter(matches_))
    return ""

def modified_items(quote, feature_end, clothes, details):
    """Follow only an uninterrupted noun phrase of registered garment modifiers."""
    matches = set()
    for items, _, start, _ in clothes:
        if start < feature_end or len(items) != 1:
            continue
        item = next(iter(items))
        cursor = feature_end
        for modifiers, _, a, b in details:
            if cursor <= a < b <= start and not quote[cursor:a].strip() and modifiers & applicable(item):
                cursor = b
        if not quote[cursor:start].strip():
            matches.add(item)
    return matches

def tagged_spans(text, anchor="", basis="본문", product_tag=False):
    clean = MASK.sub(lambda m:" "*len(m[0]), text)
    results = []
    for part in SEGMENT.finditer(clean):
        cursor=0
        for clause in SWITCH.split(part[0]):
            position=part[0].find(clause,cursor)
            cursor=position+len(clause)
            origin=part.start()+position+len(clause)-len(clause.lstrip())
            quote = clause.strip()
            if not quote:
                continue
            clothes, details = garment_terms(quote)
            comparative=bool(re.search(r'보다|비해서',quote))
            ambiguous=len(clothes)>1 or comparative
            ids = set().union(*(v[0] for v in clothes))
            # Group-qualified compounds such as #체크셔츠 contain an embedded garment.
            for keys, term, _, _ in details:
                embedded=embedded_item(term)
                if embedded:ids.add(embedded)
                if term.startswith("#"): term=term[1:]
                for key in keys:
                    for rule in VOCAB[key].get("compound_hashtag_rules",[]):
                        if normalized(rule["tag"]).lstrip("#")==normalized(term):
                            ids.update(rule.get("items",[]))
            if len(ids)==1:
                only=next(iter(ids))
                fallback=anchor if only=="trousers.trousers" and anchor.startswith("trousers.") else only
            else:
                fallback=anchor if not ids or anchor in ids else ""
            marks=sorted({m[2] for m in clothes+details})
            for is_item, group in ((True,clothes),(False,details)):
                for choices,term,start,end in group:
                    if is_item:
                        if len(choices)!=1:continue
                        item=key=next(iter(choices))
                        if key=="trousers.trousers" and anchor.startswith("trousers."):
                            item=key=anchor
                    else:
                        item=fallback
                        if ambiguous:
                            # Adjacency is insufficient; retain the feature as a standalone mention.
                            prefixed=modified_items(quote, end, clothes, details) if not comparative else set()
                            item=next(iter(prefixed)) if len(prefixed)==1 else 'unscoped'
                        if not item:
                            requires={v for k in choices for v in VOCAB[k].get("requires_items",[])}
                            if len(choices)==1 and len(requires)==1:item=next(iter(requires))
                            elif choices and all(VOCAB[k]["groups"]==["trousers"] for k in choices):
                                item="trousers.trousers"
                        hashtag=quote[start:start+1]=="#" or (start>0 and quote[start-1]=="#")
                        if not item and hashtag and len(choices)==1:item="unscoped"
                        if item not in ITEMS and item!="unscoped":continue
                        allowed=choices if item=="unscoped" else choices & applicable(item)
                        if len(allowed)!=1:continue
                        key=next(iter(allowed))
                    next_mark=next((m for m in marks if m>=end),len(quote))
                    sentiment="mention" if product_tag or ambiguous else direction(quote[end:next_mark])
                    modifies_garment = not is_item and any(end <= a and not quote[end:a].strip()
                                                           for _, _, a, _ in clothes)
                    if not modifies_garment and not product_tag and not ambiguous and sentiment=="mention" and "?" not in quote and "？" not in quote:
                        before=quote[:start]
                        if re.search(r"(?:예쁜|이쁜|마음에\s*드는|맘에\s*드는|만족스러운)\s+$",before):
                            sentiment="positive"
                        elif re.search(r"(?:불편한|거슬리는|아쉬운|실망스러운)\s+$",before):
                            sentiment="negative"
                    snippet=text[origin+max(0,start-55):origin+max(end,min(len(quote),end+95))]
                    results.append(dict(item_id=item,feature_id=key,term=term,quote=snippet,sentiment=sentiment,basis=basis))
    if product_tag and anchor in ITEMS and not any(h["feature_id"]==anchor for h in results) and text.strip():
        results.append(dict(item_id=anchor,feature_id=anchor,term=text.strip(),quote=text.strip(),sentiment="mention",basis=basis))
    return results
