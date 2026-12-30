"""Bounded, in-process cache of public uploads for members' saved channels."""
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
import re
from threading import Lock, Thread
import time

from channel_stats import CHANNEL, FORMAT, _date, _video_format
from shortdata import KST, VIDEO_ID, _count, _fetch


HOUR = 3600
CALLS_PER_HOUR = 20
MAX_QUEUE, MAX_CACHE = 100, 500
WEEK = timedelta(days=7)


def _recent(published, now):
    return bool(published) and now - WEEK <= datetime.fromisoformat(published) <= now


def _scan(key, channels):
    """One channels call, one playlist per channel, one shared details call."""
    playlists = {}
    for item in _fetch(key, "channels", part="contentDetails", id=",".join(channels)):
        cid = item.get("id")
        uploads = (item.get("contentDetails", {}).get("relatedPlaylists") or {}).get("uploads")
        if cid in channels and isinstance(uploads, str) and re.fullmatch(r"[A-Za-z0-9_-]{8,80}", uploads):
            playlists[cid] = uploads

    now = datetime.now(timezone.utc)
    ids, results = {}, {}
    for cid, playlist in playlists.items():
        try:
            items = _fetch(key, "playlistItems", part="contentDetails", playlistId=playlist, maxResults=10)
        except ValueError:
            continue
        results[cid] = dict(stamp=now.astimezone(KST).strftime(FORMAT), videos=[])
        for item in items[:10]:
            details = item.get("contentDetails") or {}
            vid = details.get("videoId")
            published = _date(details.get("videoPublishedAt"))
            if isinstance(vid, str) and VIDEO_ID.fullmatch(vid) and (not published or _recent(published, now)):
                ids[vid] = cid
    if not ids:
        return results

    videos = _fetch(key, "videos", part="snippet,status,statistics,contentDetails,player,liveStreamingDetails",
                    id=",".join(ids), maxWidth=720, maxHeight=720)
    for video in videos:
        vid = video.get("id")
        snip = video.get("snippet") or {}
        cid = snip.get("channelId")
        if not cid or ids.get(vid) != cid or (video.get("status") or {}).get("privacyStatus") != "public":
            continue
        title, published = snip.get("title"), _date(snip.get("publishedAt"))
        stats = video.get("statistics") or {}
        views = _count(stats.get("viewCount"))
        seconds, kind = _video_format(video)
        if isinstance(title, str) and title and views is not None and seconds > 0 and _recent(published, now):
            results[cid]["videos"].append([
                vid, title, views, seconds, published, kind,
                _count(stats.get("likeCount")), _count(stats.get("commentCount")),
            ])
    for record in results.values():
        record["videos"].sort(key=lambda row: row[4][:19], reverse=True)
    return results


class WatchFeed:
    """One shared worker. Reads never wait for network or expose other channels."""

    def __init__(self, key):
        self._key = key
        self._lock = Lock()
        self._cache = OrderedDict()
        self._queue = OrderedDict()
        self._calls = deque()
        self._running = False

    def _budget(self, now):
        while self._calls and self._calls[0] <= now - HOUR:
            self._calls.popleft()
        return CALLS_PER_HOUR - len(self._calls)

    def read(self, channel_ids):
        if not self._key:
            return {}
        now, utc = time.monotonic(), datetime.now(timezone.utc)
        result = {}
        with self._lock:
            for cid in channel_ids[:20]:
                if not isinstance(cid, str) or not CHANNEL.fullmatch(cid):
                    continue
                due, record = self._cache.get(cid, (0, None))
                if record:
                    result[cid] = dict(stamp=record["stamp"], videos=[
                        row.copy() for row in record["videos"] if _recent(row[4], utc)])
                if due <= now and len(self._queue) < MAX_QUEUE:
                    self._queue.setdefault(cid, None)
            if self._queue and not self._running and self._budget(now) >= 3:
                self._running = True
                try:
                    Thread(target=self._run, daemon=True, name="shortpa-uploads").start()
                except RuntimeError:
                    self._running = False
        return result

    def _run(self):
        while True:
            with self._lock:
                now = time.monotonic()
                size = min(5, len(self._queue), self._budget(now) - 2)
                if size < 1:
                    self._running = False
                    return
                # Leave in-flight IDs in the queue so other members coalesce.
                batch = list(self._queue)[:size]
                self._calls.extend([now] * (size + 2))
            try:
                results = _scan(self._key, batch)
            except (ValueError, AttributeError, TypeError, KeyError, OSError, OverflowError):
                results = {}
            with self._lock:
                now = time.monotonic()
                for cid in batch:
                    del self._queue[cid]
                    _, old = self._cache.pop(cid, (0, None))
                    due = now + (HOUR if cid in results else 600)
                    self._cache[cid] = due, results.get(cid, old)
                while len(self._cache) > MAX_CACHE:
                    self._cache.popitem(last=False)
