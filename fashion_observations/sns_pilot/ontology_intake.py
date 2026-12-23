"""Admission to the season corpus by catalogued garment–feature pairs."""
import csv
import json
from pathlib import Path

OBJECT_LIMIT = 30_000
SCREENING_FILE = "ontology_screening.csv"
SCREENING_FIELDS = ("snapshot_id", "source", "record_type", "record_id", "intake_status", "catalog_pairs")


def object_key(row):
    return row["source"], row["record_id"]


def admitted_keys(directory):
    path = Path(directory) / SCREENING_FILE
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {object_key(row) for row in csv.DictReader(stream) if row["intake_status"] == "admitted"}


def quota_reached(directory):
    return len(admitted_keys(directory)) >= OBJECT_LIMIT


def screen(originals, builder, previous, limit=OBJECT_LIMIT):
    if limit < 0:
        raise ValueError("The corpus limit must be nonnegative")
    pairs_by_row, first_seen = [], {}
    for raw in originals:
        pairs = sorted(set(builder.scope_pairs(raw)))
        pairs_by_row.append(pairs)
        if pairs:
            key = object_key(raw)
            observed = raw.get("first_observed_at") or raw.get("observed_at") or ""
            first_seen[key] = min(first_seen.get(key, observed), observed)
    # Keep existing objects when a later batch also contains older posts.
    ordered = sorted(first_seen, key=lambda k: (k not in previous, first_seen[k], k))
    accepted = set(ordered[:limit])
    included, log = [], []
    for raw, pairs in zip(originals, pairs_by_row, strict=True):
        status = "out_of_ontology"
        if pairs:
            status = "admitted" if object_key(raw) in accepted else "over_quota"
        if status == "admitted":
            included.append(raw)
        log.append(dict(source=raw["source"], record_type=raw["record_type"], record_id=raw["record_id"],
                        intake_status=status, catalog_pairs=json.dumps(pairs, ensure_ascii=False)))
    return included, log
