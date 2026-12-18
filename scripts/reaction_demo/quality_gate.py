"""Exclude disclosed commercial content from active observations, retaining archives."""
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
POLICY = "exclude-disclosed-commercial-v1"
TAG = re.compile(r"#\s*(?:광고|협찬|유료광고|제품제공|제품협찬|체험단|(?:sponsored|paidpartnership|ad)\b)", re.I)
PAID = re.compile(r"유료\s*광고|(?:제품|상품|원고료|활동비|서비스)(?:을|를)?\s*(?:무상으로\s*)?제공(?:받|을\s*받|[\s#.,]|$)|제휴\s*링크|affiliate\s+links?|paid\s+partnership|sponsored\s+(?:by|content)", re.I)
NEGATION = re.compile(r"^\s*(?:가|는|를|은|이)?\s*(?:없|아니|포함하지|받지\s*않|하지\s*않|없이)")


def disclosure(text):
    for match in TAG.finditer(text or ""):
        # '광고 X 브랜드' is a collaboration, not a denial of advertising.
        if not re.match(r"\s*(?:아님|없음|없이|아닙니다)", text[match.end():], re.I):
            return match[0]
    for match in PAID.finditer(text or ""):
        if not NEGATION.match(text[match.end():]):
            return match[0]
    return ""


@lru_cache(maxsize=1)
def archived_ad_roots():
    roots = set()
    for name in ("private/community_threads/originals.sqlite3", "private/eomisae_threads/originals.sqlite3"):
        path = ROOT / name
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            for source, root, text, title in db.execute("SELECT source,root_id,text,title FROM records WHERE kind='post'"):
                if disclosure((title or "") + "\n" + (text or "")):
                    roots.add((source, root.split(":", 1)[1]))
    return roots


def exclude(rows, *, archive_roots=None):
    roots = set(archived_ad_roots() if archive_roots is None else archive_roots)
    for r in rows:
        if r.get("record_type", "post") == "post" and disclosure(r["text"]):
            roots.add((r["source"].removesuffix("_comment"), r["origin_id"]))
    accepted, excluded = [], []
    for r in rows:
        reason = disclosure(r["text"])
        root = (r["source"].removesuffix("_comment"), r["origin_id"])
        parent_reason = disclosure(r.get("parent_context", ""))
        if reason or parent_reason or root in roots:
            excluded.append(dict(source=r["source"], record_id=r["record_id"], origin_id=r["origin_id"],
                                 reason="explicit_disclosure" if reason else "disclosed_parent",
                                 marker=reason or parent_reason, day=r["day"]))
        else:
            accepted.append(r)
    return accepted, excluded
