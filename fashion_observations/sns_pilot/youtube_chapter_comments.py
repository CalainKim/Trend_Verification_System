"""Locate viewers' explicit playback references without assigning a product or opinion."""
import hashlib
import re
from collections import defaultdict

from youtube_originals import CHANNELS


COMMENT_FIELDS = (
    "video_id", "comment_id", "source_group", "author_key", "published_at", "observed_at",
    "comment_url", "text", "reference_index", "reference_text", "char_start", "char_end",
    "time_seconds", "time_precision", "tolerance_seconds", "watch_url", "link_status",
    "chapter_index", "chapter_title", "chapter_kind", "start_seconds", "end_seconds",
)

# Half-open chapter intervals are matched against the whole uncertainty window.
# This pilot uses five seconds on either side of an explicitly approximate mark.
APPROX_SECONDS = 5
CLOCK = r"(?:[0-9]+:[0-5][0-9]:[0-5][0-9]|[0-9]+:[0-5][0-9])"
REFERENCES = re.compile(
    rf"(?<![\d:.])(?:(?P<clock>{CLOCK})(?![\d:]|\.\d)|"
    r"(?:(?P<minutes>[0-9]+)\s*분(?:\s*(?P<seconds>[0-9]+)\s*초)?|(?P<only_seconds>[0-9]+)\s*초)"
    r"(?=\s*(?:쯤|경|무렵|부근|근처|부분|장면|에서|에(?=\s|는|서)|부터|때)))"
    r"(?P<approx>[ \t]*(?:쯤|무렵|부근|근처|경))?"
)
URL = re.compile(r"https?://\S+")
WALL_CLOCK = re.compile(r"(?:오전|오후|[AP]M|오늘|어제)\s*$", re.I)
OWNER_KEYS = {group: {channel, hashlib.sha256(channel.encode()).hexdigest()[:20]}
              for channel, group in CHANNELS.items()}


def viewer_references(row):
    text = row["text"]
    if (str(row.get("is_channel_owner", "")).lower() in {"true", "1"}
            or row.get("author_key") in OWNER_KEYS.get(row.get("source_group"), ())):
        return []
    # Hand-maintained directories can also occur in comments with no author ID.
    chapter_lines = re.findall(rf"^\s*{CLOCK}\s+\S", text, re.M)
    if len(chapter_lines) >= 2 and (URL.search(text) or re.search("타임라인|타임스탬프|목차|챕터", text)):
        return []
    links = [m.span() for m in URL.finditer(text)]
    references = []
    for match in REFERENCES.finditer(text):
        if any(start <= match.start() < end for start, end in links) or WALL_CLOCK.search(text[:match.start()]):
            continue
        if match["clock"]:
            seconds = 0
            for value in match["clock"].split(":"):
                seconds = seconds * 60 + int(value)
        else:
            # '1분 전에', '30초쯤 걸린다' describe elapsed time.
            if re.match(r"\s*(?:전|후|동안|걸|지나|기다|소요)", text[match.end():]):
                continue
            if match["seconds"] and int(match["seconds"]) >= 60:
                continue
            seconds = int(match["minutes"] or 0) * 60 + int(match["seconds"] or match["only_seconds"] or 0)
        references.append((match, seconds))
    return references


def match_chapter(intervals, seconds, tolerance):
    if not intervals:
        return "no_chapters", None
    low, high = max(0, seconds - tolerance), seconds + tolerance
    intersect = [(start, end, chapter) for start, end, chapter in intervals
                 if start <= high and (end is None or end > low)]
    if not intersect:
        return "outside_chapters", None
    if len(intersect) != 1:
        return "ambiguous_boundary", None
    start, end, chapter = intersect[0]
    if low < start or (end is not None and high >= end):
        return "ambiguous_boundary", None
    if end is None and high > start:
        return "open_end_unverified", None
    return "matched", chapter


def link_comments(comments, chapters):
    """Return one evidence row per playback marker. Group by comment_id when counting."""
    intervals = defaultdict(list)
    for chapter in chapters:
        end = chapter["end_seconds"]
        intervals[chapter["video_id"]].append((int(chapter["start_seconds"]),
                                               int(end) if end not in ("", None) else None, chapter))
    output, seen = [], {}
    for comment in comments:
        video, cid = comment["origin_id"], comment["record_id"]
        identity = (video, comment["text"])
        if cid in seen:
            if seen[cid] != identity:
                raise ValueError(f"Conflicting snapshots for YouTube comment {cid}")
            continue
        seen[cid] = identity
        for index, (marker, seconds) in enumerate(viewer_references(comment), 1):
            tolerance = APPROX_SECONDS if marker["approx"] else 0
            status, chapter = match_chapter(intervals.get(video), seconds, tolerance)
            row = {field: "" for field in COMMENT_FIELDS}
            row.update({key: comment.get(key, "") for key in ("source_group", "author_key", "published_at",
                                                               "observed_at", "text")})
            row.update(video_id=video, comment_id=cid, comment_url=comment.get("url", ""),
                       reference_index=index, reference_text=marker.group(), char_start=marker.start(),
                       char_end=marker.end(), time_seconds=seconds, tolerance_seconds=tolerance,
                       time_precision="approximate" if tolerance else "explicit", link_status=status,
                       watch_url=f"https://www.youtube.com/watch?v={video}&t={seconds}s")
            if chapter:
                row.update({key: chapter[key] for key in ("chapter_index", "chapter_title", "chapter_kind",
                                                          "start_seconds", "end_seconds")})
            output.append(row)
    return output
