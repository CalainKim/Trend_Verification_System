"""Export locally saved YouTube viewer transcripts as per-video and per-cue CSVs."""

import argparse
import csv
import re
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from youtube_originals import CHANNELS, KST

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "private" / "early_sources_202608_11"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CUE = re.compile(r"\[(\d+(?::\d{2}){1,2})\] (.+)")
BASE = ["source", "record_id", "source_group", "record_type", "published_at", "observed_at",
        "author_key", "origin_id", "url", "text", "title", "language", "captions",
        "published_precision", "acquisition"]


def read_transcript(path, video_id):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines) < 5 or lines[0] != "YouTube transcript":
        raise ValueError(f"{path.name}: expected a YouTube viewer transcript")
    header = dict(line.split(": ", 1) for line in lines[1:4])
    if header.get("Video ID") != video_id or not header.get("Language") or not header.get("Captions"):
        raise ValueError(f"{path.name}: video ID or caption metadata mismatch")

    cues = []
    for number, line in enumerate(lines[4:], start=5):
        if not line.strip():
            continue
        match = CUE.fullmatch(line)
        if not match:
            raise ValueError(f"{path.name}: unrecognized cue at line {number}")
        clock, text = match.groups()
        pieces = [int(piece) for piece in clock.split(":")]
        if any(part >= 60 for part in pieces[1:]):
            raise ValueError(f"{path.name}: invalid time {clock}")
        seconds = 0
        for part in pieces:
            seconds = seconds * 60 + part
        if cues and seconds < cues[-1][0]:
            raise ValueError(f"{path.name}: cues are out of order")
        cues.append((seconds, text))
    if not cues:
        raise ValueError(f"{path.name}: no timestamped speech")
    return header, cues


def write_csv(path, fields, rows):
    with NamedTemporaryFile(mode="w", newline="", encoding="utf-8-sig", dir=path.parent,
                            suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def build(directory, start=date(2026, 8, 1), end=date(2026, 11, 30)):
    if start > end:
        raise ValueError("The start date must precede or equal the end date")
    inputs = directory / "transcript_inputs"
    videos, segments, seen = [], [], set()
    with (inputs / "videos.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            video_id = row["video_id"]
            if not VIDEO_ID.fullmatch(video_id) or video_id in seen:
                raise ValueError(f"Invalid or duplicate video ID: {video_id}")
            seen.add(video_id)
            published, observed = row["published_at"], row["observed_at"]
            published_time = datetime.fromisoformat(published)
            observed_time = datetime.fromisoformat(observed)
            if observed_time.utcoffset() is None:
                raise ValueError(f"{video_id}: expected an observation timestamp with offset")
            date_only = len(published) == 10
            if not date_only and published_time.utcoffset() is None:
                raise ValueError(f"{video_id}: expected a publication date or timestamp with offset")
            published_day = date.fromisoformat(published) if date_only else published_time.astimezone(KST).date()
            if (published_day > observed_time.astimezone(KST).date()
                    or (not date_only and published_time > observed_time)):
                raise ValueError(f"{video_id}: publication follows the observation")
            if not start <= published_day <= end:
                continue
            header, cues = read_transcript(inputs / f"{video_id}.txt", video_id)
            url = f"https://www.youtube.com/watch?v={video_id}"
            channel_id = row["channel_id"]
            base = dict(source="youtube", source_group=CHANNELS.get(channel_id, row["channel"]),
                        published_at=published if date_only else published_time.astimezone(KST).isoformat(),
                        observed_at=observed_time.astimezone(KST).isoformat(), author_key=channel_id, origin_id=video_id,
                        title=row["title"], language=header["Language"], captions=header["Captions"],
                        published_precision="date" if date_only else "second",
                        acquisition="youtube_viewer_transcript")
            videos.append(dict(base, record_id=video_id, record_type="transcript", url=url,
                               text="\n".join(text for _, text in cues), cue_count=len(cues)))
            for number, (seconds, text) in enumerate(cues, 1):
                segments.append(dict(base, record_id=f"{video_id}:{number}", record_type="caption_cue",
                                     url=f"{url}&t={seconds}s", text=text, cue_index=number,
                                     start_seconds=seconds))
    if not videos:
        raise ValueError("No videos in the selected period. Prior exports are preserved.")
    write_csv(directory / "youtube_transcripts.csv", BASE + ["cue_count"], videos)
    write_csv(directory / "youtube_transcript_segments.csv", BASE + ["cue_index", "start_seconds"], segments)
    return len(videos), len(segments)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 8, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 30))
    args = parser.parse_args()
    video_count, cue_count = build(args.directory, args.start, args.end)
    print(f"{video_count} video transcripts, {cue_count} cues")
    from original_classification import sync_directory
    sync_directory(args.directory)
