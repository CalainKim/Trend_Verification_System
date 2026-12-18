"""Freeze eligible source originals for a later model batch (one row per object)."""
import csv
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from combine_originals import build, local_day
from ontology_intake import OBJECT_LIMIT, admitted_keys, object_key, screen
from original_candidates import CandidateBuilder
from youtube_originals import replacement

FIELDS = ("as_of_kst", "source", "record_id", "record_types", "source_group", "published_at",
          "observed_at", "origin_id", "url", "title", "catalog_pairs", "text", "records_json")


def in_season(row, start, as_of):
    seen = row.get("observed_at")
    if not seen or local_day(seen) > as_of:
        return False
    if row.get("published_at"):
        return start <= local_day(row["published_at"]) <= as_of
    # An undated comment on an in-season upload was written after that upload
    # and no later than the day it was actually observed.
    upload = row.get("video_published_at")
    return (row["record_type"] == "top_level_comment" and bool(upload)
            and start <= local_day(upload) <= local_day(seen) <= as_of)


def freeze_csv(directory, output, start: date, as_of: date):
    if start > as_of:
        raise ValueError("Start date follows snapshot date")
    directory, output = Path(directory), Path(output)
    # Use the same source and chapter evidence as the collector, without
    # loading neural models or replacing any working classification results.
    with TemporaryDirectory(dir=directory) as tmp:
        combined = Path(tmp) / "originals.csv"
        build(directory, available_only=True, destination=combined)
        with combined.open(encoding="utf-8-sig", newline="") as stream:
            rows = [r for r in csv.DictReader(stream) if in_season(r, start, as_of)]
    builder = CandidateBuilder(directory)
    kept, log = screen(rows, builder, admitted_keys(directory), OBJECT_LIMIT)
    groups, pairs = defaultdict(list), defaultdict(set)
    for record in kept:
        groups[object_key(record)].append(record)
    for entry in log:
        if entry["intake_status"] == "admitted":
            pairs[object_key(entry)].update(map(tuple, json.loads(entry["catalog_pairs"])))
    output.parent.mkdir(parents=True, exist_ok=True)
    with replacement(output, "utf-8-sig") as target:
        writer = csv.DictWriter(target, FIELDS)
        writer.writeheader()
        for key, records in sorted(groups.items()):
            primary = records[0]
            row = {k: primary.get(k, "") for k in FIELDS}
            row.update(as_of_kst=as_of.isoformat(), record_types="|".join(r["record_type"] for r in records),
                       catalog_pairs=json.dumps(sorted(pairs[key]), ensure_ascii=False),
                       text="\n\n".join(r["text"] for r in records),
                       records_json=json.dumps(records, ensure_ascii=False, separators=(",", ":")))
            writer.writerow(row)
    return len(groups)
