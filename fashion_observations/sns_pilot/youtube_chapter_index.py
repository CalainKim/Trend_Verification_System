"""Join YouTube chapters, creator item lists, caption cues and viewer time references."""
import argparse
import csv
import json
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

from mention_extraction import extract_mentions
from youtube_chapter_comments import COMMENT_FIELDS, link_comments
from youtube_chapters import chapter_kind, parse_chapters
from youtube_originals import ARCHIVE, DEFAULT_OUT, capture_directory, read_csv
from youtube_transcripts import VIDEO_ID, write_csv


FIELDS = ("video_id", "source_group", "video_title", "published_at", "chapter_index", "chapter_title",
          "chapter_kind", "start_time", "end_time", "start_seconds", "end_seconds", "url",
          "listed_products", "product_details", "ontology_item_ids", "caption_text", "cue_count",
          "first_cue_index", "last_cue_index", "boundary_source", "end_source", "marker_evidence")


def clock(seconds):
    if seconds is None:
        return ""
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{sec:02d}" if hours else f"{minutes}:{sec:02d}"


def group_by(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return groups


def official_owners(archive, video_id, channel_id):
    path = archive / f"{video_id}.json"
    if not path.is_file():
        return set()
    metadata = json.loads(path.read_text(encoding="utf-8-sig"))
    if metadata.get("video_id") != video_id or metadata.get("channel_id") != channel_id:
        return set()
    return {c["comment_id"] for c in metadata.get("comments", []) if c.get("is_channel_owner") is True}


def timeline(description, player, duration, notes):
    sections = parse_chapters(description, duration_seconds=duration, owner_notes=notes)
    if sections:
        player_starts = {int(p["start_seconds"]) for p in player}
        kind = ("description_and_player" if player_starts == {s["start_seconds"] for s in sections}
                else "description")
        return sections, kind
    if not player:
        return [], ""
    starts = [int(p["start_seconds"]) for p in player]
    if starts != sorted(set(starts)) or starts[0] < 0 or (duration and starts[-1] >= duration):
        raise ValueError("Invalid player chapter boundaries")
    sections = []
    for row, start, end in zip(player, starts, starts[1:] + [duration]):
        title = row["chapter_title"]
        sections.append(dict(start_seconds=start, end_seconds=end, title=title, kind=chapter_kind(title),
                             products=[], evidence=title))
    return sections, "player"


def align_cues(cues, sections):
    starts = [s["start_seconds"] for s in sections]
    matches = defaultdict(list)
    for cue in cues:
        second = int(cue["start_seconds"])
        index = bisect_right(starts, second) - 1
        if index >= 0:
            end = sections[index]["end_seconds"]
            if end is None or second < end:
                matches[index].append(cue)
    return matches


def chapter_rows(video, sections, source, duration_source, cues):
    matches = align_cues(sorted(cues, key=lambda c: int(c["cue_index"])), sections)
    for i, section in enumerate(sections):
        selected = matches[i]
        products = section["products"]
        labels = [" ".join(str(p[k]) for k in ("role", "brand", "name") if p.get(k)) for p in products]
        item_ids = {m["item_id"] for label in [section["title"], *(p["name"] for p in products if p.get("name"))]
                    for m in extract_mentions(label)
                    if m.get("kind") == "garment" and m.get("item_id")}
        start, end = section["start_seconds"], section["end_seconds"]
        video_id = video["record_id"]
        yield dict(video_id=video_id, source_group=video["source_group"], video_title=video["title"],
                   published_at=video["published_at"], chapter_index=i + 1, chapter_title=section["title"],
                   chapter_kind=section["kind"], start_time=clock(start), end_time=clock(end),
                   start_seconds=start, end_seconds=end, url=f"https://www.youtube.com/watch?v={video_id}&t={start}s",
                   listed_products="\n".join(label for label in labels if label),
                   product_details=json.dumps(products, ensure_ascii=False), ontology_item_ids="|".join(sorted(item_ids)),
                   cue_count=len(selected), caption_text="\n".join(c["text"] for c in selected),
                   first_cue_index=selected[0]["cue_index"] if selected else "",
                   last_cue_index=selected[-1]["cue_index"] if selected else "", boundary_source=source,
                   end_source=section.get("end_source", "next_marker" if i + 1 < len(sections) else duration_source),
                   marker_evidence=section["evidence"])


def build(directory, archive=ARCHIVE):
    csv.field_size_limit(max(csv.field_size_limit(), 16 * 1024 * 1024))
    if not any((directory / name).is_file() for name in ("youtube_descriptions.csv", "youtube_transcripts.csv")):
        raise FileNotFoundError("Collect video descriptions or transcripts before rebuilding chapter files")
    descriptions = {r["record_id"]: r for r in read_csv(directory / "youtube_descriptions.csv")}
    videos = {r["record_id"]: r for r in read_csv(directory / "youtube_transcripts.csv")}
    videos.update(descriptions)
    supplements = {r["video_id"]: r for r in read_csv(directory / "youtube_chapter_video_evidence.csv")}
    player = group_by(read_csv(directory / "youtube_player_chapter_evidence.csv"), "video_id")
    captures = capture_directory(directory)
    supplements.update({r["video_id"]: r for r in read_csv(captures / "videos.csv")})
    player.update(group_by(read_csv(captures / "player_chapters.csv"), "video_id"))
    cues = group_by(read_csv(directory / "youtube_transcript_segments.csv"), "origin_id")
    comments = read_csv(directory / "youtube_comments.csv") + read_csv(directory / "youtube_comments_undated.csv")
    by_video = group_by(comments, "origin_id")
    all_rows = []
    for vid, video in sorted(videos.items()):
        if not VIDEO_ID.fullmatch(vid):
            raise ValueError(f"Invalid video ID: {vid}")
        evidence = supplements.get(vid, {})
        description = descriptions.get(vid, {}).get("text") or evidence.get("description", "")
        duration = video.get("duration_seconds") or evidence.get("duration_seconds")
        duration = int(duration) if duration else None
        duration_source = "video_duration" if duration else "unknown"
        owners = official_owners(archive, vid, video["author_key"])
        notes = []
        for comment in by_video[vid]:
            if comment["record_id"] in owners or str(comment.get("is_channel_owner", "")).lower() == "true":
                comment["is_channel_owner"] = True
                notes.append((comment["record_id"], comment["text"]))
        sections, source = timeline(description, player[vid], duration, notes)
        all_rows.extend(chapter_rows(video, sections, source, duration_source, cues[vid]))
    comment_rows = link_comments(comments, all_rows)
    write_csv(directory / "youtube_chapters.csv", FIELDS, all_rows)
    write_csv(directory / "youtube_chapter_comments.csv", COMMENT_FIELDS, comment_rows)
    return len(videos), len({r["video_id"] for r in all_rows}), len(all_rows), len(comment_rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT_OUT)
    total, with_chapters, count, references = build(parser.parse_args().directory)
    print(f"{with_chapters}/{total} videos have {count} chapters; {references} viewer time references")
