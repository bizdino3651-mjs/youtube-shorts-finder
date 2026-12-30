"""On-demand public Shorts observations. No user, query or URL is cached."""
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime
from threading import Lock
import time

from channel_stats import CHANNEL, FORMAT, _date, _video_format
from search_store import _pacific_day
from shortdata import KST, VIDEO_ID, _count, _fetch, compact_timeline

TTL = 600
MAX_VIDEOS = 256
DAILY_CALLS = 300
_budget_lock = Lock()
_day, _used = "", 0
_unavailable = "공개 쇼츠의 조회수를 확인할 수 없어요. 영상과 공개 상태를 확인해 주세요."
_retry = "지금 영상을 조회할 수 없어요. 잠시 후 다시 시도해 주세요."


class _Limit(Exception):
    pass


def _request(key, endpoint, **kwargs):
    # Share a single process-wide ceiling, including failed requests and peer lookups.
    global _day, _used
    with _budget_lock:
        day = _pacific_day(time.time())
        if day != _day:
            _day, _used = day, 0
        if _used >= DAILY_CALLS:
            raise _Limit
        _used += 1
    return _fetch(key, endpoint, **kwargs)


def _videos(key, ids):
    return _request(key, "videos", id=",".join(ids), maxWidth=720, maxHeight=720,
                    part="snippet,statistics,contentDetails,player,liveStreamingDetails,status",
                    fields="items(id,status(privacyStatus),snippet(title,channelId,channelTitle,"
                           "publishedAt,liveBroadcastContent),statistics(viewCount,likeCount,commentCount),"
                           "contentDetails(duration),player(embedWidth,embedHeight),"
                           "liveStreamingDetails(actualStartTime,scheduledStartTime))")


def _public(item, stamp):
    if (item.get("status") or {}).get("privacyStatus") != "public":
        return None
    sn, stats = item.get("snippet") or {}, item.get("statistics") or {}
    cid, title = sn.get("channelId"), sn.get("title")
    channel, published = sn.get("channelTitle", ""), _date(sn.get("publishedAt"))
    seconds, kind = _video_format(item)
    views = _count(stats.get("viewCount"))
    if (kind != "short" or views is None or not isinstance(cid, str)
            or not CHANNEL.fullmatch(cid) or not isinstance(channel, str)
            or not isinstance(title, str) or not title or not published):
        return None
    row = [item["id"], title, channel, views, seconds, stamp, stamp, views, "", None,
           published, _count(stats.get("likeCount")), _count(stats.get("commentCount")), "", cid]
    return [row, [seconds, kind]]


def _peers(key, vid, cid):
    # YouTube's uploads playlist has the UU prefix. Check the actual owner again.
    listing = _request(key, "playlistItems", playlistId="UU"+cid[2:], maxResults=21,
                       part="contentDetails", fields="items(contentDetails(videoId))")
    ids = {}
    for item in listing[:21]:
        other = (item.get("contentDetails") or {}).get("videoId")
        if isinstance(other, str) and VIDEO_ID.fullmatch(other) and other != vid:
            ids[other] = None
    if not ids:
        return []
    videos = _videos(key, ids)
    stamp = datetime.fromtimestamp(time.time(), KST).strftime(FORMAT)
    for item in videos:
        if item.get("id") not in ids:
            continue
        entry = _public(item, stamp)
        if entry and entry[0][14] == cid:
            ids[item["id"]] = entry
    return sorted((v for v in ids.values() if v), key=lambda v: v[0][10][:19], reverse=True)[:20]


class VideoLookup:
    """Cache one instance across sessions. Return independent copies to callers."""
    def __init__(self, key):
        self._key = key.strip() if isinstance(key, str) else ""
        self._cache = OrderedDict()
        self._lock = Lock()
        self._stripes = [Lock() for _ in range(32)]

    def read(self, vid):
        if not isinstance(vid, str) or not VIDEO_ID.fullmatch(vid):
            raise ValueError("유효한 쇼츠 영상 ID를 입력해 주세요.")
        if not self._key:
            raise ValueError("YouTube API 키가 연결되지 않아 영상을 조회할 수 없어요.")
        # Coalesce concurrent reads of the same id without holding the cache lock over HTTP.
        with self._stripes[hash(vid) % len(self._stripes)]:
            now = time.time()
            with self._lock:
                for old in [k for k, v in self._cache.items() if now-v[0] >= 28*86400]:
                    del self._cache[old]
                cached = self._cache.get(vid)
                if cached and 0 <= now - cached[0] < TTL:
                    self._cache.move_to_end(vid)
                    return deepcopy(cached[1])
            try:
                items = _videos(self._key, [vid])
                now = time.time()
                stamp = datetime.fromtimestamp(now, KST).strftime(FORMAT)
                item = next((i for i in items if i.get("id") == vid), {})
                target = _public(item, stamp)
            except _Limit:
                raise ValueError("오늘의 개별 영상 조회 한도에 도달했어요.") from None
            except Exception:
                raise ValueError(_retry) from None
            if not target:
                with self._lock:
                    self._cache.pop(vid, None)
                raise ValueError(_unavailable)
            row, fmt = target
            try:
                peers = _peers(self._key, vid, row[14])
            except Exception:
                peers = []  # Comparison is optional, never spend calls retrying it.
            cutoff = datetime.fromtimestamp(now - 28*86400, KST).strftime(FORMAT)
            points = []
            if cached and cached[1]["row"][14] == row[14]:
                points = [p for p in cached[2] if cutoff < p[0] < stamp][-149:]
            points.append([stamp, row[3]])  # Preserve downward corrections for the UI.
            row[6:8] = points[0]
            result = dict(row=row, fmt=fmt, timeline=compact_timeline(points, preserve_latest_pair=True), peers=peers)
            with self._lock:
                self._cache[vid] = now, result, points
                self._cache.move_to_end(vid)
                while len(self._cache) > MAX_VIDEOS:
                    self._cache.popitem(last=False)
            return deepcopy(result)
