"""Read creator-written timelines and the products explicitly listed for each chapter."""
import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit


CLOCK = r"(?:\d{1,3}:)?\d{1,3}:\d{2}"
MARKER = re.compile(rf"^\s*(?:[-•▶]\s*)?[\[(]?(?P<start>{CLOCK})"
                    rf"(?:\s*[-–~～]\s*(?P<end>{CLOCK}))?[\])]?"
                    r"(?:\s+|\s*[-–|]\s*|(?=[가-힣A-Za-z📍]))(?P<title>.+?)\s*$")
URL = re.compile(r"https?://[^\s<>]+", re.I)
OUTFIT = re.compile(r"(?:\blook\s*#?\s*(\d+)\b|코디\s*#?\s*(\d+)\b|(\d+)\s*[번반]\s*코디)", re.I)
CATALOG_OUTFIT = re.compile(r"^(.+?\s*\+\s*.+?\s+코디\s*(\d+))\s*$")
ROLE = re.compile(r"^(아우터|상의|하의|이너|신발|가방|벨트|타이|목도리|셔츠|모자|안경|양말|액세서리|상|하|아)(\d*)"
                  r"(?=\s|[:：-]|$)\s*(.*?)\s*$")
SIZE = re.compile(r"^(?:[2-5]?X{0,3}[SLM]|\d+(?:\s*사이즈|\s*size)?|free|one\s*size)?$", re.I)
BRAND = re.compile(r"^([^/\[\]:,]{1,30}?)(?:\s+[-–]\s*|[-–]\s+|,\s+)(.+)$")
COLLAB = re.compile(r"^\[([^\[\]]+?)\s*[x×]\s*([^\[\]]+)\]\s*(.+)$", re.I)
CREATOR_NAMES = {"패션플래닛", "너드킹", "nerdking", "fashionplanet", "깡스타일리스트", "깡스", "오정규",
                 "에이프롬", "에이프롬 áfrom", "áfrom", "afrom"}
CATALOG_HEADER = re.compile(r"^[^A-Za-z0-9가-힣]*(?:착용(?:한)?\s*(?:이너|제품|의상|아이템)|(?:영상\s*속\s*)?제품)\s*정보")
EDITORIAL_BRAND = re.compile(r"가을|겨울|트렌드|아이템|스타일|아우터|이너|올\s*해|느좋|1티어|필수|주제|"
                             r"keyword|^(?:핏|소재|잡화|컬러)$", re.I)
BULLET = re.compile(r"^(?:[🔹🔸✅•]\s*|\d+[\ufe0f\u20e3]+\s*|\d+[.)]\s*)")
GENERAL = re.compile(r"오프닝|인트로|도입부|opening|intro", re.I)
CLOSING = re.compile(r"아웃트로|엔딩|마무리|구독[!·,\s]+좋아요|outro|closing", re.I)
SECTION_NOTE = re.compile(r"기간|마감|오픈|라이브\s*시작|선착순|종료", re.I)


def chapter_kind(title):
    """An editorial topic alone does not identify a specific product."""
    if GENERAL.fullmatch(title.strip(" .!-")):
        return "intro"
    if CLOSING.search(title):
        return "outro"
    if OUTFIT.search(title):
        return "outfit"
    return "topic"


def seconds(value):
    parts = [int(v) for v in value.split(":")]
    if any(v >= 60 for v in parts[1:]):
        raise ValueError(f"Invalid clock: {value}")
    return sum(v * (60 ** i) for i, v in enumerate(reversed(parts)))


def _markers(lines):
    runs = [[]]
    for index, line in enumerate(lines):
        match = MARKER.fullmatch(line)
        if not match:
            continue
        title = match["title"].lstrip("-–| \t")
        if not title or (SECTION_NOTE.search(title) and re.search(r"오전|오후|까지|시작|행사|~|\d+:\d+", title)):
            continue
        try:
            start = seconds(match["start"])
            end = seconds(match["end"]) if match["end"] else None
        except ValueError:
            return []
        if end is not None and start >= end:
            return []
        if runs[-1] and start <= runs[-1][-1][0]:
            if start != 0:
                return []
            runs.append([])
        runs[-1].append((start, end, title, index))
    # A second, different timeline is ambiguous. Never sort timestamps from
    # competing lists into a single sequence.
    signature = [m[:3] for m in runs[0]]
    if any([m[:3] for m in run] != signature for run in runs[1:]):
        return []
    return runs[0] if len(signature) >= 2 or (len(signature) == 1 and signature[0][1] is not None) else []


def _product_url(text):
    match = URL.search(text)
    if not match:
        return ""
    url = match[0].rstrip(".,)>]")
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.").lower()
    if host in {"vo.la", "buly.kr"} and parts.path.strip("/"):
        return url
    if re.search(r"/(?:goods|products?)/", parts.path, re.I):
        return url
    return ""


def _product(label, url, evidence, source_id):
    label = URL.sub("", label).strip(" -–")
    if not label:
        return None
    label = re.sub(r"^\[LOOK\s*\d+\]\s*", "", label, flags=re.I)
    label = BULLET.sub("", label, count=1).strip()
    role = ""
    match = ROLE.match(label)
    if match:
        slot, number, tail = match.groups()
        # A concrete product can start with a generic word, e.g. "셔츠 재킷".
        # Slot rows in the two channels use a colon, a dash, or a size before the link.
        if (":" in tail or "：" in tail or tail.startswith("-") or " -" in tail
                or ", " in tail or SIZE.fullmatch(tail)):
            role = {"상": "상의", "하": "하의", "아": "아우터"}.get(slot, slot) + number
            label = tail.lstrip(" :：-").strip()
            if re.match(r"^(?:[\w.]+\s+-\s*)?\((?:품절|대체)", label):
                label = ""  # a size and substitution note do not name a product
            if SIZE.fullmatch(label):
                label = ""
    brand = ""
    collab = COLLAB.match(label)
    split = BRAND.match(label)
    if collab:
        first, second, name = (part.strip() for part in collab.groups())
        if first.casefold() in CREATOR_NAMES:
            brand, label = second, name
        elif second.casefold() in CREATOR_NAMES:
            brand, label = first, name
    elif role and (tag := re.fullmatch(r"\[([^]\[]+)\]\s*(.+)", label)):
        brand, label = tag[1].strip(), tag[2].strip()
    elif split and not EDITORIAL_BRAND.search(split[1]):
        brand, label = split[1].strip(), split[2].strip()
    if not label and not role:
        return None
    return dict(role=role, name=label, brand=brand, url=url, evidence=evidence, source_id=source_id,
                relation="alternative" if "대체" in evidence else "listed")


def _entries(lines, source_id):
    """Only a visible product link directly attached to its label is eligible."""
    for i, line in enumerate(lines):
        url = _product_url(line)
        if not url:
            continue
        label = line
        evidence = line
        if not URL.sub("", line).strip(" -–"):
            if i == 0 or not lines[i-1].strip() or URL.search(lines[i-1]):
                continue
            label = lines[i-1]
            evidence = label + "\n" + line
        product = _product(label, url, evidence, source_id)
        if product:
            yield product


def _title_key(label):
    # Ignore catalogue size / colour-count suffixes and an explicit product code;
    # keep other modifiers because they may distinguish two otherwise similar items.
    label = re.sub(r"\s+(?:[A-Z]{2,}[A-Z\d-]*\d[A-Z\d-]*|\[\d+\s*COLORS?\]|"
                   r"\d+\s+COLORS?)(?=\s*$)", "", label).strip()
    label = re.sub(r"\s+(?:\[\d+\s*colou?rs?\]|\d+\s*colou?rs?)$", "", label, flags=re.I)
    return re.sub(r"\s+", " ", label).strip().casefold()


def _catalogs(sources):
    names = defaultdict(list)
    outfits = {}
    for source_id, text in sources:
        lines = text.splitlines()
        # Time-linked rows are handled within their own section.
        markers = [i for i, line in enumerate(lines) if MARKER.fullmatch(line)]
        catalog = lines[:markers[0]] if markers else lines
        for product in _entries(catalog, source_id):
            if product["name"]:
                names[_title_key(product["name"])].append(product)
        headings = [(i, match[2]) for i, line in enumerate(catalog)
                    if (match := CATALOG_OUTFIT.fullmatch(line.strip()))]
        counts = Counter(number for _, number in headings)
        for j, (i, number) in enumerate(headings):
            if counts[number] != 1 or number in outfits:
                continue
            stop = headings[j+1][0] if j+1 < len(headings) else len(catalog)
            products = [p for p in _entries(catalog[i+1:stop], source_id) if p["role"]]
            if products:
                outfits[number] = products
    return names, outfits


def parse_chapters(text, *, duration_seconds=None, owner_notes=()):
    """Return half-open intervals. Owner notes must be verified as belonging to the uploader.

    Each optional (comment_id, text) pair supplements a creator catalog. All
    time boundaries come from the description; no comment guesses a boundary.
    """
    lines = text.splitlines()
    markers = _markers(lines)
    if not markers:
        return []
    if duration_seconds is not None and (duration_seconds <= 0 or markers[-1][0] >= duration_seconds):
        return []
    names, outfits = _catalogs([("description", text), *owner_notes])
    look_numbers = [next(v for v in m.groups() if v) if (m := OUTFIT.search(title)) else ""
                    for _, _, title, _ in markers]
    counts = Counter(look_numbers)
    result = []
    for pos, (start, end, title, line_no) in enumerate(markers):
        next_mark = markers[pos+1] if pos+1 < len(markers) else None
        limit = next_mark[0] if next_mark else duration_seconds
        if end is not None and limit is not None and end > limit:
            return []
        basis = "description_range" if end is not None else (
            "next_marker" if next_mark else "video_duration" if duration_seconds is not None else "unknown")
        kind = chapter_kind(title)
        products = []
        if kind not in ("intro", "outro"):
            end_line = next_mark[3] if next_mark else len(lines)
            # A repeated copy of the timeline marks the end of the first copy's last block.
            block = [title]
            for line in lines[line_no+1:end_line]:
                if MARKER.fullmatch(line) or re.fullmatch(r"[-─—]{3,}", line.strip()) or CATALOG_HEADER.match(line.strip()):
                    break
                block.append(line)
            products = list(_entries(block, "description"))
            if not products and look_numbers[pos] and counts[look_numbers[pos]] == 1:
                products = outfits.get(look_numbers[pos], [])
            if not products:
                candidate = title
                split = BRAND.fullmatch(title)
                if split and EDITORIAL_BRAND.search(split[1]):
                    candidate = re.sub(r"\s+(?:사이즈 가이드|스타일링 방법|\(\d+\))$", "", split[2])
                options = names.get(_title_key(candidate), [])
                if len({p["url"] for p in options}) == 1:
                    products = options[:1]
                    if kind == "topic":
                        kind = "item"
            if (kind == "topic" and not products and re.search(r"\s+[-–]", title) and BRAND.fullmatch(title)
                    and re.search(r"/\s*(?:[2-5]?X{0,3}[SLM]|\d+\s*size)\s*$", title, re.I)):
                product = _product(title, "", lines[line_no], "description")
                if product and product["brand"]:
                    products = [product]
                    kind = "item"
            if kind == "topic" and len(products) == 1 and not products[0]["role"]:
                if _title_key(title) in names or products[0]["evidence"].splitlines()[0] == title:
                    kind = "item"
        result.append(dict(start_seconds=start, end_seconds=end if end is not None else limit,
                           title=title, kind=kind, products=products, evidence=lines[line_no],
                           end_source=basis))
    return result
