"""Shared paths and the project's item-scoped fashion vocabulary."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPORT = ROOT / "fashion_mvp/collection_export"
STUDY = ROOT / "private/community_praise"
BUILD = ROOT / "build/local-demo"
CACHE = ROOT / "fashion_observations/.work/sns_pilot"
COMMENTS = Path(os.environ.get("REACTION_COMMENTS_DB", ROOT / "private/local_demo/comments.sqlite"))
CATALOG = BUILD / "catalog.sqlite"
VOCAB = {v["id"]: v for v in json.loads((EXPORT / "vocabulary.json").read_text(encoding="utf8"))}
GROUPS = {"trousers": "바지", "outerwear": "아우터", "tops": "상의"}
ITEMS = {key: v["label"] for key, v in VOCAB.items() if v["axis"] == "item"}
SCOPES = {**GROUPS, **ITEMS}


def in_scope(item, scope):
    return item == scope or item.partition(".")[0] == scope


def features(scope):
    group = scope.partition(".")[0]
    return {key: v for key, v in VOCAB.items() if v["axis"] != "item"
            and group in v["groups"] and not key.startswith(("color.", "color_effect."))
            and (scope in GROUPS or not v.get("requires_items") or scope in v["requires_items"])}


def feature_name(key):
    return "스트레이트 핏" if key == "trousers.leg_shape.straight" else VOCAB[key]["label"]
