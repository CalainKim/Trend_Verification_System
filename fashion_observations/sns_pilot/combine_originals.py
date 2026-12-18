"""Build the private reading CSV from source snapshots, excluding discovery rows and caption cues."""
import argparse
import csv
from datetime import date, datetime
from pathlib import Path

from youtube_originals import DEFAULT_OUT, KST, replacement


FILES = {
    "community.csv": {"community_post"},
    "bluesky.csv": {"post", "reply"},
    "youtube_descriptions.csv": {"video_description"},
    "youtube_transcripts.csv": {"transcript"},
    "youtube_comments.csv": {"top_level_comment"},
    "youtube_comments_undated.csv": {"top_level_comment"},
}
FIELDS = ("source", "record_id", "source_group", "record_type", "published_at", "observed_at",
          "author_key", "origin_id", "url", "text", "title", "published_month_kst",
          "published_precision", "published_relative", "video_published_at", "first_observed_at",
          "parent_id", "quote_id", "item_ids", "acquisition", "source_file")


def local_day(value):
    if len(value) == 10:
        return date.fromisoformat(value)
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError(f"Expected a date or timestamp with a timezone: {value}")
    return instant.astimezone(KST).date()


def publication(row):
    published = row["published_at"]
    if published:
        return local_day(published).isoformat()[:7], "date" if len(published) == 10 else "second"
    # A viewer comment may show only "N days ago". Both bounds must fall in the
    # same calendar month before the month itself can be reported with confidence.
    if row.get("video_published_at") and row["observed_at"]:
        first = local_day(row["video_published_at"])
        last = local_day(row["observed_at"])
        if first > last:
            raise ValueError("Video publication follows comment observation")
        if (first.year, first.month) == (last.year, last.month):
            return first.isoformat()[:7], "month_from_video_and_observation"
    return "", "unknown"


def build(directory, *, available_only=False, destination=None):
    csv.field_size_limit(16 * 1024 * 1024)
    ids, units = set(), set()
    destination = destination if destination is not None else directory / "originals.csv"
    inputs = [name for name in FILES if not available_only or (directory / name).is_file()]
    if not inputs:
        raise FileNotFoundError(f"No collected source snapshots in {directory}")
    with replacement(destination, "utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for filename in inputs:
            types = FILES[filename]
            with (directory / filename).open(encoding="utf-8-sig", newline="") as src:
                for row in csv.DictReader(src):
                    key = (row["source"], row["record_type"], row["record_id"])
                    if row["record_type"] not in types or not row["text"].strip() or not all(key):
                        raise ValueError(f"Invalid original in {filename}: {key}")
                    if key in ids:
                        raise ValueError(f"Duplicate source record in {filename}: {key}")
                    ids.add(key)
                    units.add((row["source"], row["record_id"]))
                    month, precision = publication(row)
                    merged = {field: row.get(field, "") for field in FIELDS}
                    merged.update(published_month_kst=month, published_precision=precision, source_file=filename,
                                  first_observed_at=row.get("first_observed_at") or row["observed_at"],
                                  acquisition=row.get("acquisition") or row.get("provenance") or "")
                    writer.writerow(merged)
    return len(ids), len(units)


if __name__ == "__main__":
    from original_classification import sync_directory

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--snapshot-csv", type=Path, help="Write one row per eligible source object without model inference")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 8, 1))
    parser.add_argument("--as-of", type=date.fromisoformat, help="Inclusive KST snapshot date")
    args = parser.parse_args()
    if args.snapshot_csv:
        from season_csv import freeze_csv
        if not args.as_of:
            parser.error("--snapshot-csv needs --as-of")
        print(f"{freeze_csv(args.directory, args.snapshot_csv, args.start, args.as_of)} unique source objects")
    else:
        if args.as_of:
            parser.error("--as-of applies to --snapshot-csv")
        sync_directory(args.directory)
