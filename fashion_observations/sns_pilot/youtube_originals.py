"""Snapshot official YouTube uploads and top-level comments for the Korean fashion panel.

Run with no arguments for the pilot. A project YOUTUBE_API_KEY unlocks uploads
pagination and comments. Without one, use each channel's public Atom feed and
keep dated video descriptions separate from previously observed undated comments.
An optional youtube_viewer_comments.json in the output directory holds timestamped
captures from the viewer's newest-first top-level list, with pinned comments skipped.
Transcripts obtained from the video viewer are managed separately.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from ontology_intake import quota_reached

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "private" / "early_sources_202608_11"
ARCHIVE = ROOT / "private" / "착장관계_20261125"
CHANNELS = {
    "UC9vu2JsuE7g-1r9HkYkOopw": "패션플래닛",
    "UCWgkZKlOeBTlO9H1y5tb-PQ": "너드킹",
    "UC8a6z7i9qypp9PqJ_0HhBrw": "깡스타일리스트",
    "UCjD3iAk_WIUkiUk1tHYP9Cw": "오정규",
    "UCb3RcfZTXh4_ZMZy-sLaLPw": "에이프롬",
}
KST = timezone(timedelta(hours=9))
FIELDS = ("source", "record_id", "source_group", "record_type", "published_at", "observed_at",
          "author_key", "origin_id", "url", "text", "title", "provenance", "published_relative",
          "video_published_at", "first_observed_at", "published_month_kst", "viewer_rank",
          "duration_seconds", "is_channel_owner")
ATOM = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
        "m": "http://search.yahoo.com/mrss/"}
API = "https://www.googleapis.com/youtube/v3/"


def instant(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("time zone required")
    return stamp


def in_window(value, start, end):
    return start <= instant(value).astimezone(KST).date() <= end


def duration_seconds(value):
    parts = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value or "")
    if not parts:
        return ""
    result = sum(int(component or 0) * unit for component, unit in zip(parts.groups(), (86400, 3600, 60, 1)))
    return result or ""


@contextmanager
def replacement(path, encoding):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding=encoding, newline="", dir=path.parent,
                                     delete=False) as stream:
        tmp = Path(stream.name)
        try:
            yield stream
            stream.close()
            tmp.replace(path)
        finally:
            stream.close()
            tmp.unlink(missing_ok=True)


def save_csv(path, rows):
    with replacement(path, "utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: (row["published_at"], row["record_id"])))


def read_csv(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def unexpired_rows(path, start, end, now):
    return {row["record_id"]: row for row in read_csv(path)
            if in_window(row["published_at"], start, end)
            and now - instant(row["observed_at"]) < timedelta(days=30)}


def keep_first_seen(current, prior, *extra):
    for rid, row in current.items():
        times = [row.get("first_observed_at") or row["observed_at"]]
        for known in (prior, *extra):
            if rid in known:
                times.append(known[rid].get("first_observed_at") or known[rid]["observed_at"])
        row["first_observed_at"] = min(times, key=instant)


def api_key():
    if os.environ.get("YOUTUBE_API_KEY"):
        return os.environ["YOUTUBE_API_KEY"]
    config = ROOT / ".env"
    if config.is_file():
        for line in config.read_text(encoding="utf-8-sig").splitlines():
            name, equal, value = line.partition("=")
            if equal and name.strip() == "YOUTUBE_API_KEY":
                return value.strip().strip("'").strip('"')
    return ""


class SourceError(Exception):
    pass


def fetch(url, params, key=""):
    headers = {"User-Agent": "FashionObservationPilot/1.0"}
    if key:
        headers["X-Goog-Api-Key"] = key
    request = Request(url + "?" + urlencode(params), headers=headers)
    try:
        with urlopen(request, timeout=18) as response:
            return response.read()
    except HTTPError as exc:
        try:
            reason = json.loads(exc.read())["error"]["errors"][0]["reason"]
        except (ValueError, KeyError, IndexError):
            reason = "http_error"
        raise SourceError(f"HTTP {exc.code} {reason}") from None
    except (URLError, TimeoutError, OSError) as exc:
        raise SourceError(type(exc).__name__) from None


def video(channel, vid, title, description, published, observed, source):
    return dict(source="youtube", source_group=CHANNELS[channel], record_id=vid,
                record_type="video_description", origin_id=vid, author_key=channel,
                title=title, text=description, published_at=published, observed_at=observed,
                url="https://www.youtube.com/watch?v=" + vid, provenance=source,
                video_published_at=published)


def comment(parent, cid, author, text, observed, provenance, stamp="", relative=""):
    # When the exact timestamp is absent, a month is certain only if both bounds agree.
    upper_month = instant(observed).astimezone(KST).strftime("%Y-%m")
    lower_month = instant(parent["published_at"]).astimezone(KST).strftime("%Y-%m")
    month = instant(stamp).astimezone(KST).strftime("%Y-%m") if stamp else (
        lower_month if lower_month == upper_month else "")
    return dict(source="youtube", source_group=parent["source_group"], record_id=cid,
                record_type="top_level_comment", origin_id=parent["record_id"], author_key=author,
                title=parent["title"], text=text, published_at=stamp, observed_at=observed,
                url=parent["url"] + "&lc=" + cid, provenance=provenance, published_relative=relative,
                video_published_at=parent["published_at"], published_month_kst=month)


def merge_observation(comments, row):
    previous = comments.get(row["record_id"])
    if previous:
        if previous["origin_id"] != row["origin_id"]:
            raise ValueError("A comment ID belongs to conflicting videos")
        if instant(previous["observed_at"]) > instant(row["observed_at"]):
            row, previous = previous, row
        keep_first_seen({row["record_id"]: row}, {row["record_id"]: previous})
    comments[row["record_id"]] = row


def viewer_comments(path, start, end, now):
    comments = {}
    if not path.is_file():
        return comments
    for capture in json.loads(path.read_text(encoding="utf-8-sig"))["captures"]:
        published, seen = capture["video_published_at"], capture["observed_at"]
        if not in_window(published, start, end) or not in_window(seen, start, end):
            continue
        age = now - instant(seen)
        if age < timedelta(0) or age >= timedelta(days=30):
            continue
        if (instant(seen) < instant(published) or capture["sort"] != "newest"
                or capture["pinned_excluded"] is not True):
            raise ValueError("Invalid newest-first viewer capture")
        parent = video(capture["channel_id"], capture["video_id"], capture["title"], "", published, seen,
                       "youtube_watch_ui")
        for item in capture["comments"]:
            if not item["id"] or not item["text"].strip() or item["rank"] < 1:
                raise ValueError("Missing comment ID, text or rank in viewer capture")
            row = comment(parent, item["id"], item.get("author_key", ""), item["text"], seen,
                          "youtube_watch_ui_newest_unpinned", relative=item["published_relative"])
            row["viewer_rank"] = item["rank"]
            merge_observation(comments, row)
    return comments


def capture_directory(out):
    nested = out / "channel_expansion"
    if not nested.exists() and ((out / "videos.csv").is_file() or (out / "comments.csv").is_file()):
        return out
    return nested


def channel_captures(out, start, end, now):
    """Load public watch-page observations from the dated channel backfill."""
    folder = capture_directory(out)
    videos, comments = {}, {}
    for item in read_csv(folder / "videos.csv"):
        vid, channel = item["video_id"], item["channel_id"]
        if channel not in CHANNELS or not in_window(item["published_at"], start, end):
            continue
        seen = instant(item["observed_at"])
        if not timedelta(0) <= now - seen < timedelta(days=30):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) or instant(item["published_at"]) > seen:
            raise ValueError("Invalid video observation")
        row = video(channel, vid, item["title"], item["description"], item["published_at"],
                    item["observed_at"], item["provenance"])
        row["duration_seconds"] = item["duration_seconds"]
        videos[vid] = row
    for raw in read_csv(folder / "comments.csv"):
        parent = videos.get(raw["origin_id"])
        if not parent:
            vid, issued = raw["origin_id"], raw.get("video_published_at", "")
            if (not issued or not in_window(issued, start, end) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid)
                    or raw.get("source_group") not in CHANNELS.values()):
                continue
            # A stand-alone comment sample has already verified its video on the watch page.
            parent = dict(source_group=raw["source_group"], record_id=vid, published_at=issued,
                          title=raw["title"], url=f"https://www.youtube.com/watch?v={vid}")
        if not raw["record_id"] or not raw["text"].strip() or raw["record_type"] != "top_level_comment":
            raise ValueError("Invalid viewer comment")
        seen = instant(raw["observed_at"])
        if not timedelta(0) <= now - seen < timedelta(days=30):
            continue
        if seen < instant(parent["published_at"]):
            raise ValueError("Comment observation precedes its video")
        if raw["published_at"]:
            published = instant(raw["published_at"])
            if published > seen or published < instant(parent["published_at"]):
                raise ValueError("Comment publication is outside its video/observation bounds")
            if not in_window(raw["published_at"], start, end):
                continue
        elif not in_window(raw["observed_at"], start, end):
            continue
        row = comment(parent, raw["record_id"], raw.get("author_key", ""), raw["text"], raw["observed_at"],
                      raw["provenance"], stamp=raw["published_at"], relative=raw.get("published_relative", ""))
        for key in ("viewer_rank", "is_channel_owner"):
            row[key] = raw.get(key, "")
        merge_observation(comments, row)
    return videos, comments


def feed_videos(channel, now):
    data = fetch("https://www.youtube.com/feeds/videos.xml", {"channel_id": channel})
    for item in ElementTree.fromstring(data).findall("a:entry", ATOM):
        if item.findtext("yt:channelId", namespaces=ATOM) != channel:
            continue
        yield video(channel, item.findtext("yt:videoId", namespaces=ATOM),
                    item.findtext("a:title", "", ATOM), item.findtext("m:group/m:description", "", ATOM),
                    item.findtext("a:published", namespaces=ATOM), now, "official_channel_atom")


def archive_rows(start, end, now):
    videos, comments, captions = {}, {}, {}
    for path in ARCHIVE.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        channel = data.get("channel_id")
        if channel not in CHANNELS or not in_window(data["published_at"], start, end):
            continue
        seen = data["retrieved_at"]
        if now - instant(seen) >= timedelta(days=30):
            continue
        vid = data["video_id"]
        row = video(channel, vid, data["title"], data["description"], data["published_at"],
                    seen, "archived_20261125")
        row["duration_seconds"] = data.get("duration_seconds") or ""
        videos[vid] = row
        captions[vid] = {"checked_at": seen, "tracks": data.get("caption_tracks", []),
                         "saved_cues": len(data.get("transcript_segments", [])),
                         "previous_result": data.get("transcript_attempts", [])}
        for item in data.get("comments", []):
            # A relative label can refer to an edit, not an exact posting time.
            cid = item["comment_id"]
            if item.get("text") and cid:
                comments[cid] = comment(row, cid, item.get("author_key", ""), item["text"], seen,
                                        "archived_20261125_undated", relative=item.get("published_relative", ""))
                comments[cid]["is_channel_owner"] = item.get("is_channel_owner", "")
    return videos, comments, captions


def collect_uploads(channel, key, now, start, end):
    """Bound the pilot to public upload-playlist pages. Report any cap explicitly."""
    result, flags = {}, {}
    cursor = ""
    for _ in range(12):
        params = dict(part="contentDetails", playlistId="UU" + channel[2:], maxResults=50)
        if cursor:
            params["pageToken"] = cursor
        page = json.loads(fetch(API + "playlistItems", params, key))
        dates = []
        ids = []
        for item in page.get("items", []):
            detail = item["contentDetails"]
            if detail.get("videoPublishedAt"):
                dates.append(instant(detail["videoPublishedAt"]).astimezone(KST).date())
                if start <= dates[-1] <= end:
                    ids.append(detail["videoId"])
        if ids:
            data = json.loads(fetch(API + "videos", dict(part="snippet,contentDetails", id=",".join(ids)), key))
            for item in data.get("items", []):
                snip = item["snippet"]
                if snip["channelId"] == channel and in_window(snip["publishedAt"], start, end):
                    vid = item["id"]
                    result[vid] = video(channel, vid, snip["title"], snip["description"], snip["publishedAt"],
                                        now, "official_youtube_data_api")
                    result[vid]["duration_seconds"] = duration_seconds(item["contentDetails"].get("duration"))
                    flags[vid] = item["contentDetails"].get("caption")
        cursor = page.get("nextPageToken")
        if not cursor or (dates and max(dates) < start):
            return result, flags, "date_boundary_or_end"
    return result, flags, "12_page_cap"


def latest_comments(parent, key, now, start, end, pages):
    rows, token = [], ""
    for _ in range(pages):
        params = dict(part="snippet", videoId=parent["record_id"], maxResults=100,
                      order="time", textFormat="plainText")
        if token:
            params["pageToken"] = token
        data = json.loads(fetch(API + "commentThreads", params, key))
        for thread in data.get("items", []):
            item = thread["snippet"]["topLevelComment"]
            snip = item["snippet"]
            if in_window(snip["publishedAt"], start, end) and snip.get("textDisplay"):
                aid = snip.get("authorChannelId", {}).get("value", "")
                author = hashlib.sha256(aid.encode()).hexdigest()[:20] if aid else ""
                rows.append(comment(parent, item["id"], author, snip["textDisplay"], now,
                                    "official_youtube_data_api_plaintext", stamp=snip["publishedAt"]))
                rows[-1]["is_channel_owner"] = (aid == parent["author_key"]) if aid else ""
        token = data.get("nextPageToken")
        if not token:
            return rows, "end"
    return rows, "page_cap"


def collect(out, start, end, pages, *, saved_only=False, include_archive=True):
    now = datetime.now(KST)
    stamp = now.isoformat(timespec="seconds")
    key = "" if saved_only else api_key()
    archive_videos, undated, old_captions = archive_rows(start, end, now) if include_archive else ({}, {}, {})
    viewer = viewer_comments(out / "youtube_viewer_comments.json", start, end, now)
    extra_videos, extra_comments = channel_captures(out, start, end, now)
    for row in extra_comments.values():
        if not row["published_at"]:
            merge_observation(viewer, row)
    viewer_videos = {row["origin_id"] for row in viewer.values()} | {r["origin_id"] for r in extra_comments.values()}
    for row in viewer.values():
        merge_observation(undated, row)
    previous_videos = unexpired_rows(out / "youtube_descriptions.csv", start, end, now)
    previous_comments = unexpired_rows(out / "youtube_comments.csv", start, end, now)
    coverage_path = out / "youtube_coverage.json"
    previous_coverage = json.loads(coverage_path.read_text(encoding="utf-8")) if coverage_path.is_file() else {}
    # Once the API supersedes an archived thread, keyless runs must not revive the old copy.
    replaced_archives = set(previous_coverage.get("replaced_archive_threads", []))
    viewer_checked_through = previous_coverage.get("viewer_threads_reconciled_through", {})
    unavailable_videos = set(previous_coverage.get("unavailable_archived_videos", []))
    videos = {**archive_videos, **extra_videos}
    for vid in unavailable_videos:
        videos.pop(vid, None)
    for vid, row in previous_videos.items():
        if vid not in videos or instant(row["observed_at"]) > instant(videos[vid]["observed_at"]):
            videos[vid] = row
    live, flags, channels, checked = {}, {}, {}, {}
    for channel, name in CHANNELS.items():
        state = channels[name] = {"channel_id": channel, "comment_status_by_video": {}}
        if saved_only:
            state["upload_scan"] = "loaded saved public observations"
            continue
        try:
            recent = list(feed_videos(channel, stamp))
            state["feed_entries"] = len(recent)
            for row in recent:
                if in_window(row["published_at"], start, end):
                    previous = videos.get(row["record_id"], {})
                    if previous.get("duration_seconds"):
                        row["duration_seconds"] = previous["duration_seconds"]
                    videos[row["record_id"]] = row
                    unavailable_videos.discard(row["record_id"])
        except (SourceError, ElementTree.ParseError, ValueError) as exc:
            state["feed_error"] = str(exc)
        if key:
            try:
                uploads, caption_flags, coverage = collect_uploads(channel, key, stamp, start, end)
                state["upload_scan"] = coverage
                unavailable_videos.difference_update(uploads)
                if coverage == "date_boundary_or_end":
                    for vid in [vid for vid, row in videos.items()
                                if row["author_key"] == channel and vid not in uploads]:
                        del videos[vid]
                        checked[vid] = "videoUnavailable"
                        if vid in archive_videos or vid in extra_videos or vid in viewer_videos:
                            unavailable_videos.add(vid)
                videos.update(uploads)
                flags.update(caption_flags)
            except SourceError as exc:
                state["upload_scan"] = str(exc)
        else:
            state["upload_scan"] = "no_api_key; latest Atom window and recent local observations only"
        parents = [r for r in videos.values() if r["author_key"] == channel]
        parents.sort(key=lambda row: row["published_at"], reverse=True)
        if not key:
            if parents:
                try:
                    sample, status = latest_comments(parents[0], "", stamp, start, end, 1)
                    live.update((r["record_id"], r) for r in sample)
                    state["comment_status_by_video"][parents[0]["record_id"]] = status
                except SourceError as exc:
                    state["comment_status_by_video"][parents[0]["record_id"]] = str(exc)
            continue
        for parent in parents:
            try:
                rows, status = latest_comments(parent, key, stamp, start, end, pages)
                live.update((r["record_id"], r) for r in rows)
            except SourceError as exc:
                status = str(exc)
                if "quotaExceeded" in status or "dailyLimitExceeded" in status:
                    state["comment_status_by_video"][parent["record_id"]] = status
                    break
            state["comment_status_by_video"][parent["record_id"]] = status

    for channel in channels.values():
        checked.update(channel["comment_status_by_video"])
    for vid, status in checked.items():
        if status == "end" or "commentsDisabled" in status or "videoNotFound" in status or status == "videoUnavailable":
            if vid in archive_videos:
                replaced_archives.add(vid)
            if vid in viewer_videos:
                viewer_checked_through[vid] = now.isoformat()
    # A complete fresh page set supersedes old rows, including withdrawn comments.
    # On a capped scan or a transient failure a recent cached row retains its old timestamp.
    def can_keep(vid):
        status = checked.get(vid, "")
        return ((vid in videos or vid in viewer_videos) and vid not in unavailable_videos
                and status not in {"end", "videoUnavailable"} and "commentsDisabled" not in status
                and "videoNotFound" not in status)

    fresh_ids = set(live)
    for cid, row in extra_comments.items():
        if row["published_at"] and cid not in live and can_keep(row["origin_id"]):
            cutoff = viewer_checked_through.get(row["origin_id"])
            if not cutoff or instant(row["observed_at"]) > instant(cutoff):
                live[cid] = row
    for cid, row in previous_comments.items():
        if cid not in live and can_keep(row["origin_id"]):
            live[cid] = row
    keep_first_seen(videos, previous_videos, archive_videos, extra_videos)
    keep_first_seen(live, previous_comments, undated)
    keep_first_seen(undated, {})
    descriptions = [row for row in videos.values() if row.get("text", "").strip()]
    save_csv(out / "youtube_descriptions.csv", descriptions)
    save_csv(out / "youtube_comments.csv", live.values())
    reconciled = []
    for cid, row in undated.items():
        vid = row["origin_id"]
        if cid in live or not can_keep(vid):
            continue
        if cid in viewer:
            cutoff = viewer_checked_through.get(vid)
            if cutoff and instant(row["observed_at"]) <= instant(cutoff):
                continue
        elif vid in replaced_archives:
            continue
        reconciled.append(row)
    save_csv(out / "youtube_comments_undated.csv", reconciled)
    report = {"requested_video_window_kst": [str(start), str(end)], "run_at": stamp,
              "run_mode": "saved_observations" if saved_only else "live",
              "api_key_available": bool(key), "scope": "public uploads in window, top-level comments; capped per video",
              "comment_page_cap": pages, "channels": channels, "archive_caption_observations": old_captions,
              "api_caption_flags": flags, "dated_comments": len(live), "comments_refreshed_this_run": len(fresh_ids),
              "undated_comments": len(reconciled),
              "archived_undated_comments": sum(r["record_id"] not in viewer for r in reconciled),
              "viewer_undated_comments": sum(r["record_id"] in viewer for r in reconciled),
              "viewer_threads_reconciled_through": viewer_checked_through,
              "replaced_archive_threads": sorted(replaced_archives),
              "unavailable_archived_videos": sorted(unavailable_videos),
              "descriptions": len(descriptions), "caption_source": "This command only records Data API caption flags and prior observations. Browser transcript exports are separate.",
              "storage": "Regenerate within 30 days to refresh or remove API data; private snapshot only."}
    if saved_only and previous_coverage.get("run_mode") == "live":
        report["last_live_scan"] = {k: previous_coverage[k] for k in (
            "run_at", "requested_video_window_kst", "api_key_available", "comment_page_cap", "channels",
            "api_caption_flags", "comments_refreshed_this_run") if k in previous_coverage}
    elif saved_only and "last_live_scan" in previous_coverage:
        report["last_live_scan"] = previous_coverage["last_live_scan"]
    with replacement(coverage_path, "utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
    return report


def channel_capture_scope(captures, start, end):
    out = captures.parent if captures.name == "channel_expansion" else captures
    coverage = out / "youtube_coverage.json"
    if coverage.is_file():
        previous = json.loads(coverage.read_text(encoding="utf-8"))["requested_video_window_kst"]
        old_start, old_end = (date.fromisoformat(value) for value in previous)
        start, end = min(start, old_start), max(end, old_end)
    elif (captures / "coverage.json").is_file():
        prior_scans = json.loads((captures / "coverage.json").read_text(encoding="utf-8"))
        for scan in prior_scans:
            start = min(start, date.fromisoformat(scan["start"]))
            end = max(end, date.fromisoformat(scan["end"]))
    return out, start, end


def sync_channel_captures(out, start, end):
    from original_classification import sync_directory

    collect(out, start, end, 1, saved_only=True, include_archive=out.resolve() == DEFAULT_OUT.resolve())
    sync_directory(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 8, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 30))
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--comment-pages", type=int, default=1, help="100 newest threads per page and video")
    parser.add_argument("--saved-only", action="store_true", help="Merge saved public observations without network requests")
    args = parser.parse_args()
    end = min(args.end, datetime.now(KST).date())
    if args.start > end or args.comment_pages < 1:
        parser.error("invalid window or comment page count")
    if not args.saved_only and quota_reached(args.out):
        print("시즌 원문 수집 한도에 도달했습니다.")
        return
    result = collect(args.out, args.start, end, args.comment_pages, saved_only=args.saved_only)
    print(json.dumps({key: result[key] for key in ("run_at", "api_key_available", "descriptions",
                                                   "dated_comments", "undated_comments", "archived_undated_comments",
                                                   "viewer_undated_comments")}))
    from original_classification import sync_directory
    sync_directory(args.out)


if __name__ == "__main__":
    main()
