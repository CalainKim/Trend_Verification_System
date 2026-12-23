"""Sample public Korean fashion boards and retain timestamped originals internally.

The Eomisae feed is a discovery feed. Only the article's own content node
qualifies as its body. Mapssi's display of month and day cannot date a record
to a particular year. DC Inside has no automated adapter.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from ontology_intake import quota_reached


KST = timezone(timedelta(hours=9))
OUT = Path(__file__).resolve().parents[2] / "private" / "early_sources_202608_11"
UA = "FashionObservationPilot/1.0"
HOSTS = {"eomisae": "https://eomisae.co.kr", "mapssi": "https://mapssiguide.com"}
FIELDS = ("source", "record_id", "source_group", "record_type", "published_at",
          "observed_at", "author_key", "origin_id", "url", "text", "title",
          "displayed_date", "category", "status", "first_observed_at")


def now():
    return datetime.now(KST).isoformat(timespec="seconds")


class _CheckedRedirect(HTTPRedirectHandler):
    def __init__(self, reader):
        self.reader = reader

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.reader.allowed(newurl):
            raise ValueError("redirect outside permitted source paths")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Reader:
    def __init__(self, source, base=None):
        self.base = base or HOSTS[source]
        self.rules = RobotFileParser(self.base + "/robots.txt")
        self.opener = build_opener(_CheckedRedirect(self))
        policy = self._read(self.base + "/robots.txt").decode("utf-8-sig")
        if "<html" in policy.lower() or "<!doctype html" in policy.lower():
            raise ValueError("robots.txt returned an HTML page")
        self.rules.parse(policy.splitlines())
        self.delay = max(1, self.rules.crawl_delay(UA) or 0)
        self.last = time.monotonic()

    def _read(self, url):
        with self.opener.open(Request(url, headers={"User-Agent": UA}), timeout=15) as response:
            if urlsplit(response.url).netloc != urlsplit(self.base).netloc:
                raise ValueError("unexpected redirect")
            return response.read()

    def allowed(self, url):
        return (urlsplit(url)[:2] == urlsplit(self.base)[:2]
                and self.rules.can_fetch(UA, url))

    def get(self, url):
        if not self.allowed(url):
            raise ValueError("source path unavailable to this reader")
        time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
        try:
            return self._read(url)
        finally:
            self.last = time.monotonic()


def row(source, post_id, title, category, board="fe"):
    group = "자유게시판" if source == "eomisae" else "오늘의 착장"
    if source == "eomisae" and board == "dl":
        group = "데일리룩"
    elif source == "eomisae" and board == "os":
        group = "패션정보"
    path = f"/{board}/" if source == "eomisae" else "/community/daily/"
    return dict.fromkeys(FIELDS, "") | {
        "source": source, "record_id": post_id, "origin_id": post_id, "source_group": group,
        "record_type": "discovery", "observed_at": now(), "url": HOSTS[source] + path + post_id,
        "title": title, "category": category, "status": "listed",
    }


def eomisae_feed(raw):
    for item in ElementTree.fromstring(raw).findall("./channel/item"):
        url = item.findtext("link", "")
        match = re.fullmatch(r"https://eomisae\.co\.kr/fe/(\d+)/?", url)
        if not match:
            continue
        record = row("eomisae", match[1], item.findtext("title", ""), "|".join(
            node.text for node in item.findall("category") if node.text))
        if item.findtext("pubDate"):
            stamp = parsedate_to_datetime(item.findtext("pubDate"))
            if stamp.utcoffset() is not None:
                record["published_at"] = stamp.astimezone(KST).isoformat()
        yield record


def mapssi_list(raw):
    seen = set()
    for link in BeautifulSoup(raw, "html.parser").select("li a[href]"):
        match = re.fullmatch(r"/community/daily/([\w-]+)", link["href"])
        if match and match[1] not in seen:
            seen.add(match[1])
            title = link.select_one("p")
            yield row("mapssi", match[1], (title or link).get_text(" ", strip=True), "오늘의 착장")


def eomisae_board(raw, board):
    soup = BeautifulSoup(raw, "html.parser")
    for link in soup.select(".card_content h3 a[href]"):
        match = re.fullmatch(rf"/{board}/(\d+)/?", link["href"])
        title = link.get_text(" ", strip=True)
        if match and title and "전체 공개로 전환" not in title and title != "list_ad_link":
            yield row("eomisae", match[1], title, "데일리룩" if board == "dl" else "패션정보", board)


def eomisae_daily(raw):
    return eomisae_board(raw, "dl")


def body_text(node):
    for element in node.select("script, style"):
        element.decompose()
    for br in node.find_all("br"):
        br.replace_with("\n")
    for block in node.select("p, div, li, blockquote"):
        block.append("\n")
    return "\n".join(line.strip() for line in node.get_text().splitlines() if line.strip())


def read_article(record, raw):
    soup = BeautifulSoup(raw, "html.parser")
    if record["source"] == "eomisae":
        post = re.escape(record["record_id"])
        marker = re.compile(rf"^document_{post}_(\d+)$")
        node = soup.find(class_=marker)
        if node:
            author = next(marker.match(cls)[1] for cls in node["class"] if marker.match(cls))
            record["author_key"] = hashlib.sha256(("eomisae:" + author).encode()).hexdigest()[:16]
        if not record["title"]:
            title = soup.select_one('meta[property="og:title"]')
            if title:
                record["title"] = title.get("content", "").rsplit(" - ", 2)[0]
    else:
        node = soup.select_one("article .prose-editorial")
        article = soup.find("article")
        if article:
            displayed = article.find(string=re.compile(r"^\s*\d{1,2}\.\d{1,2}\s*$"))
            record["displayed_date"] = displayed.strip() if displayed else ""
    if node is None:
        record["status"] = "body_unavailable"
        return ""
    meta = soup.select_one('meta[property="og:article:published_time"], '
                           'meta[property="article:published_time"], meta[itemprop="datePublished"]')
    if meta and meta.get("content"):
        stamp = datetime.fromisoformat(meta["content"].replace("Z", "+00:00"))
        if stamp.utcoffset() is not None:
            record["published_at"] = stamp.astimezone(KST).isoformat()
    record["observed_at"] = now()
    if not record["published_at"]:
        record["status"] = "publication_year_unknown"
        return ""
    parts = []
    if record["source"] == "eomisae" and record["source_group"] == "데일리룩":
        for tr in soup.select("table.et_vars tr"):
            th, td = tr.find("th"), tr.find("td")
            if th and td and td.get_text(strip=True):
                parts.append(th.get_text(" ", strip=True) + "\t" + td.get_text(" ", strip=True))
    parts.append(body_text(node))
    text = "\n".join(p for p in parts if p)
    record["status"] = "full_body" if text else "no_visible_body_text"
    return text


def collect(source, args):
    discovered, originals, errors = {}, [], []
    try:
        reader = Reader(source)
        if source == "eomisae":
            try:
                records = list(eomisae_feed(reader.get(reader.base + "/fe/rss")))
            except (OSError, ValueError, ElementTree.ParseError) as err:
                if isinstance(err, HTTPError) and err.code in (401, 403, 429):
                    raise
                errors.append(f"/fe/rss listing: {err}")
                records = []
            candidates = [r for r in records if "패션" in r["category"]][:args.limit]
            for board in ("dl", "os"):
                try:
                    listed = list(eomisae_board(reader.get(reader.base + "/" + board), board))
                    records.extend(listed)
                    candidates.extend(listed[:args.limit])
                except (HTTPError, URLError, TimeoutError, ValueError) as err:
                    if isinstance(err, HTTPError) and err.code in (401, 403, 429):
                        raise
                    errors.append(f"/{board} listing: {err}")
            for url in args.eomisae_url:
                match = re.fullmatch(r"https://eomisae\.co\.kr/(fe|dl|os)/(\d+)/?", url)
                if not match:
                    raise ValueError("invalid explicit Eomisae article URL")
                candidates.append(row(source, match[2], "", "지정 패션글", match[1]))
        else:
            records = list(mapssi_list(reader.get(reader.base + "/community/daily")))
            candidates = records[:args.limit]
        discovered = {r["record_id"]: r for r in records}
        latest = list(dict.fromkeys(r["record_id"] for r in candidates))
        for candidate in candidates:
            discovered.setdefault(candidate["record_id"], candidate)
        for post_id in latest:
            record = discovered[post_id]
            try:
                text = read_article(record, reader.get(record["url"]))
            except (HTTPError, URLError, TimeoutError, ValueError) as err:
                record["status"] = "detail_error"
                errors.append(f"{post_id}: {err}")
                if isinstance(err, HTTPError) and err.code in (401, 403, 429):
                    break
                continue
            if text:
                local_date = datetime.fromisoformat(record["published_at"]).astimezone(KST).date()
                if args.start <= local_date <= args.end and record["published_at"] <= record["observed_at"]:
                    originals.append(record | {"text": text, "record_type": "community_post"})
                else:
                    record["status"] = "outside_window"
    except (HTTPError, URLError, TimeoutError, ValueError, ElementTree.ParseError) as err:
        errors.append(str(err))
    return list(discovered.values()), originals, errors


def merge_csv(path, additions):
    existing = {}
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            existing = {(r["source"], r["record_id"]): r for r in csv.DictReader(stream)}
    for old in existing.values():
        old["first_observed_at"] = old.get("first_observed_at") or old["observed_at"]
    for record in additions:
        key = (record["source"], record["record_id"])
        if key not in existing or record["status"] != "listed":
            prior = existing.get(key, {})
            first_seen = prior.get("first_observed_at") or prior.get("observed_at") or record["observed_at"]
            existing[key] = record | {"first_observed_at": first_seen}
    with NamedTemporaryFile("w", encoding="utf-8-sig", newline="", dir=path.parent,
                            delete=False) as stream:
        tmp = Path(stream.name)
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        writer.writerows(sorted(existing.values(), key=lambda r: (r["source"], r["published_at"], r["record_id"])))
    tmp.replace(path)
    return list(existing.values())


@contextmanager
def writer_lock(path):
    # The operating system releases this lock even when the process is interrupted.
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 8, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 30))
    parser.add_argument("--limit", type=int, default=5, help="Maximum unique details per board per run")
    parser.add_argument("--eomisae-url", action="append", default=[], help="Additional known /fe/, /dl/, or /os/ article")
    parser.add_argument("--output-dir", type=Path, default=OUT)
    args = parser.parse_args()
    if args.start > args.end or args.limit < 1:
        parser.error("check the date range and positive detail limit")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with writer_lock(args.output_dir / ".community-writer.lock"):
        if quota_reached(args.output_dir):
            print("시즌 원문 수집 한도에 도달했습니다.")
            return
        output = args.output_dir / "community_coverage.json"
        if output.exists():
            previous = json.loads(output.read_text(encoding="utf-8"))
            if (previous["start"], previous["end"]) != (args.start.isoformat(), args.end.isoformat()):
                parser.error("use a separate output directory for a different date range")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(zip(HOSTS, pool.map(lambda s: collect(s, args), HOSTS)))
        coverage = {"start": args.start.isoformat(), "end": args.end.isoformat(), "observed_at": now(),
                    "latest_detail_limit_per_board": args.limit, "sources": {}}
        originals, discoveries = [], []
        for source, (discovery, full, errors) in results.items():
            coverage["sources"][source] = {"listed": len(discovery), "originals_observed": len(full),
                                            "statuses": dict(Counter(r["status"] for r in discovery)),
                                            "errors": errors}
            originals.extend(full)
            discoveries.extend(discovery)
        merged = merge_csv(args.output_dir / "community.csv", originals)
        merge_csv(args.output_dir / "community_discovery.csv", discoveries)
        coverage["stored_by_month"] = dict(sorted(Counter(r["published_at"][:7] for r in merged).items()))
        with NamedTemporaryFile("w", encoding="utf-8", dir=output.parent, delete=False) as stream:
            json.dump(coverage, stream, ensure_ascii=False, indent=2)
            tmp = Path(stream.name)
        tmp.replace(output)
        print(json.dumps(coverage, ensure_ascii=True))
    from original_classification import sync_directory
    sync_directory(args.output_dir)


if __name__ == "__main__":
    main()
