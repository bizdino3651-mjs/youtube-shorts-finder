"""Hourly channel snapshots for 숏파. Uses public YouTube list endpoints only."""

from collections import defaultdict
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import random
import re
from statistics import median
import tempfile
import time
from urllib.parse import urlsplit

import landing
from shortdata import KST, VIDEO_ID, _fetch, _seconds, load_catalog, sample

CHANNEL = re.compile(r"UC[A-Za-z0-9_-]{22}")
SHOPPING = re.compile("추천템|애착템|꿀템|내돈내산|최애템|쇼핑|화장품|뷰티|립밤|왓츠인")
MAX_CHANNELS = 450
BATCH = 16
FORMAT_BATCHES = 8  # up to 400 public videos per run, shared across all members
FORMAT = "%Y-%m-%d %H:%M:%S"


def _count(value):
    text = str(value)
    return int(text) if re.fullmatch("[0-9]{1,19}", text) else None


def _avatar(url):
    if not isinstance(url, str) or len(url) > 800:
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme == "https" and parts.netloc in ("yt3.ggpht.com", "yt3.googleusercontent.com"):
        return url
    return ""


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", value):
        return ""
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return ""
    return value


def _priority(rows, now):
    """Give the preview, member home and momentum list priority, then rotate."""
    if not rows:
        return []
    recent = max(r[5] for r in rows)
    seen = defaultdict(list)
    for row in rows:
        seen[row[2]].append(row[3])
    med = {c: median(v) for c, v in seen.items()}
    def speed(r):
        days = (datetime.fromisoformat(r[5]) - datetime.fromisoformat(r[6])).total_seconds() / 86400
        return (r[3] - r[7]) / days if days > 0 else 0

    def score(r):
        age = (datetime.fromisoformat(recent) - datetime.fromisoformat(r[5])).total_seconds() / 86400
        relative = math.log10((r[3] + 1) / (med[r[2]] + 1)) if len(seen[r[2]]) >= 3 else 0
        return (1.5 * (r[4] > 0) + 3 * bool(re.search("[가-힣]", r[1])) + 2 * bool(SHOPPING.search(r[1]))
                + math.log10(1 + r[3]) + math.log10(1 + max(speed(r), 0))
                + min(2, relative) - min(4, age / 7))

    shorts = [r for r in rows if 0 < r[4] <= 180]
    picks = {}
    for row in sorted(shorts, key=score, reverse=True):
        picks.setdefault(row[2], row)
        if len(picks) == 5:
            break
    top = sorted(shorts, key=lambda r: (speed(r), r[3]), reverse=True)
    rotated = list(rows)
    random.Random(now.strftime("%Y%m%d%H")).shuffle(rotated)
    featured = sample(rows)[:3] + list(picks.values()) + top[:5]
    return list(dict.fromkeys(r[0] for r in featured + rotated))


def _uploads(key, cid, playlist):
    items = _fetch(key, "playlistItems", part="contentDetails", playlistId=playlist, maxResults=50)
    ids = {}
    for item in items:
        vid = (item.get("contentDetails") or {}).get("videoId")
        if isinstance(vid, str) and VIDEO_ID.fullmatch(vid):
            ids[vid] = None
    if not ids:
        return []
    details = _fetch(key, "videos", part="snippet,statistics,contentDetails,status", id=",".join(ids))
    for item in details:
        vid = item.get("id")
        snip = item.get("snippet") or {}
        if vid not in ids or snip.get("channelId") != cid:
            continue
        if (item.get("status") or {}).get("privacyStatus") != "public":
            continue
        title = snip.get("title")
        published = _date(snip.get("publishedAt"))
        views = _count((item.get("statistics") or {}).get("viewCount"))
        duration = (item.get("contentDetails") or {}).get("duration")
        seconds = _seconds(duration) if isinstance(duration, str) else 0
        if published and isinstance(title, str) and title and views is not None and seconds > 0:
            ids[vid] = [vid, title, views, seconds, published]
    return sorted((v for v in ids.values() if v), key=lambda v: v[4][:19], reverse=True)[:50]


def _snapshot(key, item, now):
    cid = item["id"]
    info = item["snippet"]
    playlist = item["contentDetails"]["relatedPlaylists"]["uploads"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", playlist):
        return None
    videos = _uploads(key, cid, playlist)
    if not videos or not isinstance(info.get("title"), str):
        return None
    counts = item["statistics"]
    thumbs = info.get("thumbnails") or {}
    avatar = (thumbs.get("medium") or thumbs.get("default") or {}).get("url")
    return dict(stamp=now.strftime(FORMAT), name=info["title"], avatar=_avatar(avatar),
                created=_date(info.get("publishedAt")),
                subs=None if counts.get("hiddenSubscriberCount") else _count(counts.get("subscriberCount")),
                views=_count(counts.get("viewCount")), count=_count(counts.get("videoCount")), videos=videos)


def _write(path, data):
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as output:
            temp = Path(output.name)
            json.dump(data, output, ensure_ascii=False, separators=(",", ":"))
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def _video_format(item):
    """Return measured length and a conservative classification, never a CSV placeholder."""
    snippet = item.get("snippet") or {}
    duration = (item.get("contentDetails") or {}).get("duration")
    seconds = _seconds(duration) if isinstance(duration, str) else 0
    if item.get("liveStreamingDetails") or snippet.get("liveBroadcastContent") in ("live", "upcoming"):
        return seconds, "live"
    if not seconds:
        return 0, "unknown"
    published = _date(snippet.get("publishedAt"))
    if seconds > 180 or (seconds > 60 and published and published[:10] < "2024-10-15"):
        return seconds, "regular"
    # videos.list preserves aspect ratio with maxWidth/maxHeight. Thumbnail
    # dimensions, search filters and duration alone do not identify Shorts.
    player = item.get("player") or {}
    w, h = _count(player.get("embedWidth")), _count(player.get("embedHeight"))
    if not w or not h or (seconds > 60 and not published):
        return seconds, "unknown"
    return seconds, "short" if h >= w else "regular"


def _formats(rows, key, previous, now, deadline):
    """Recheck old placeholders without modifying the historical observations."""
    today = now.date().isoformat()
    cutoff = (now - timedelta(days=28)).date().isoformat()
    retry = (now - timedelta(days=2)).date().isoformat()
    formats, pending = {}, []
    for row in rows:
        vid = row[0]
        if row[4] > 180 or not VIDEO_ID.fullmatch(vid):
            continue
        entry = previous.get(vid)
        if (isinstance(entry, list) and len(entry) == 3 and isinstance(entry[2], str)
                and cutoff < entry[2] <= today):
            formats[vid] = entry
            if entry[1] not in ("unknown", "live") or entry[2] > retry:
                continue
        pending.append(row)

    def growth(row):
        seconds = (datetime.fromisoformat(row[5]) - datetime.fromisoformat(row[6])).total_seconds()
        return (row[3] - row[7]) / seconds if seconds > 0 else 0

    # Interleave the three tabs so a partial backfill serves all sort orders.
    ordered = zip(sorted(pending, key=growth, reverse=True),
                  sorted(pending, key=lambda r: r[3], reverse=True),
                  sorted(pending, key=lambda r: r[5], reverse=True))
    ids = list(dict.fromkeys(r[0] for group in ordered for r in group))[:50 * FORMAT_BATCHES]
    for start in range(0, len(ids), 50):
        if time.monotonic() >= deadline:
            break
        batch = ids[start:start + 50]
        try:
            items = _fetch(key, "videos", id=",".join(batch), maxWidth=720, maxHeight=720,
                           part="snippet,contentDetails,player,liveStreamingDetails",
                           fields="items(id,snippet(publishedAt,liveBroadcastContent),contentDetails(duration),"
                                  "player(embedWidth,embedHeight),liveStreamingDetails(actualStartTime,scheduledStartTime))")
            found = {v["id"]: _video_format(v) for v in items if v.get("id") in batch}
        except (ValueError, AttributeError, TypeError):
            print("::warning::영상 형식 확인을 중단하고 기존 결과를 유지합니다.")
            break
        for vid in batch:
            seconds, kind = found.get(vid, (0, "unknown"))
            formats[vid] = [seconds, kind, today]
    counts = {kind: sum(v[1] == kind for v in formats.values())
              for kind in ("short", "regular", "live", "unknown")}
    print(f"영상 형식 확인 {counts}")
    return formats


def update(rows, key, path="channel_stats.json", now=None, *, source_revision=None):
    """Bound channel snapshots and batched video checks to the same deadline."""
    deadline = time.monotonic() + 150
    now = (now or datetime.now(KST)).astimezone(KST)
    path = Path(path)
    old = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    cutoff = (now - timedelta(days=28)).strftime(FORMAT)
    fresh = (now - timedelta(days=1)).strftime(FORMAT)
    channels = {cid: snap for cid, snap in old.get("channels", {}).items()
                if CHANNEL.fullmatch(cid) and cutoff <= snap["stamp"] <= now.strftime(FORMAT)}
    known = old.get("map", {})
    mapped = {}
    for row in rows:
        cid = row[14] or known.get(row[0])
        if isinstance(cid, str) and CHANNEL.fullmatch(cid):
            mapped[row[0]] = cid

    order = _priority(rows, now)
    legacy = [vid for vid in order if vid not in mapped][:50]
    if legacy:
        try:
            for item in _fetch(key, "videos", part="snippet", id=",".join(legacy)):
                cid = item.get("snippet", {}).get("channelId")
                if item.get("id") in legacy and isinstance(cid, str) and CHANNEL.fullmatch(cid):
                    mapped[item["id"]] = cid
        except (ValueError, TypeError, AttributeError):
            print("::warning::일부 기존 영상의 채널 ID 조회를 건너뜁니다.")

    targets = list(dict.fromkeys(mapped[v] for v in order if v in mapped
                                 and channels.get(mapped[v], {}).get("stamp", "") <= fresh))[:BATCH]
    updated = 0
    if targets:
        try:
            details = _fetch(key, "channels", part="snippet,statistics,contentDetails", id=",".join(targets))
        except ValueError:
            details = []
        by_id = {item["id"]: item for item in details if isinstance(item, dict) and item.get("id") in targets}
        for cid in targets:
            if time.monotonic() >= deadline:
                break
            try:
                current = _snapshot(key, by_id[cid], now)
            except (KeyError, AttributeError, TypeError, ValueError):
                continue
            if current:
                channels[cid] = current
                updated += 1
        if updated < len(targets):
            print("::warning::일부 채널 정보를 갱신하지 못해 이전 기록을 유지합니다.")
    keep = sorted(channels, key=lambda c: channels[c]["stamp"], reverse=True)[:MAX_CHANNELS]
    formats = _formats(rows, key, old.get("formats", {}), now, deadline)
    result = {"channels": {cid: channels[cid] for cid in keep}, "map": mapped, "formats": formats}
    if source_revision:
        result["landing"] = {"revision": source_revision, "overview": landing.overview(rows)}
    if result != old and (old or mapped or keep or source_revision):
        _write(path, result)
    print(f"채널 개요 갱신 {updated}개, 보유 {len(keep)}개")
    return result


def update_catalog(key, base_path="shorts_history.csv", path="channel_stats.json"):
    """Generate the guest summary from the same local rows as the channel charts."""
    before = landing.revision(base_path)
    rows = load_catalog(base_path)
    # A concurrent collection must not label a mixed read as current.
    stable = before if before and before == landing.revision(base_path) else None
    return update(rows, key, path, source_revision=stable)


if __name__ == "__main__":
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if api_key:
        try:
            update_catalog(api_key)
        except (OSError, ValueError, AttributeError, TypeError, KeyError):
            print("::warning::채널 개요를 갱신하지 못해 기존 기록을 유지합니다.")
    else:
        print("::warning::채널 개요 수집용 키가 없습니다.")
