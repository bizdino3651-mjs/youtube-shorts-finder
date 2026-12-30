"""ShortPa's shared, bounded public-video refresh and measured growth windows."""
from datetime import datetime
from itertools import chain
import sqlite3
import threading
import time

from channel_stats import CHANNEL, FORMAT, _video_format
from search_store import _pacific_day
from shortdata import KST, VIDEO_ID, _count, _day_change, _fetch, compact_timeline

HOUR = 3600
INTERVAL = 300
PULSE_CALLS = 500
SPIKE = 10_000


def reserve_call(store, scope, limit, now):
    """Reserve before network I/O. All sessions and process restarts share the local cap."""
    day = _pacific_day(now)
    with store._db(True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS tracking_calls "
                   "(scope TEXT PRIMARY KEY, day TEXT NOT NULL, calls INTEGER NOT NULL)")
        row = db.execute("SELECT day,calls FROM tracking_calls WHERE scope=?", (scope,)).fetchone()
        used = row["calls"] if row and row["day"] == day else 0
        if used >= limit:
            return False
        db.execute("INSERT OR REPLACE INTO tracking_calls VALUES(?,?,?)", (scope, day, used + 1))
    return True


class _Budget(Exception):
    pass


def clock(stamp):
    return datetime.fromtimestamp(stamp, KST).strftime(FORMAT)


def prioritize(rows, formats, timeline, now):
    """Keep a stable watchlist, while measuring videos with a real baseline due now."""
    lo, hi = clock(now - 26 * HOUR), clock(now - 22 * HOUR)
    popular, due, small = [], [], []
    for r in rows:
        vid = r[0]
        kind = formats.get(vid, [0, ""])[1]
        if kind in ("live", "regular") or r[4] > 180 or not VIDEO_ID.fullmatch(vid):
            continue
        if lo <= r[5] <= hi or lo <= r[6] <= hi or any(lo <= p[0] <= hi for p in timeline.get(vid, ())):
            due.append(r)
        if r[3] >= 1_000_000 and (r[9] is None or 0 <= r[9] <= 10_000):
            small.append(r)
        if kind == "short":
            popular.append(r)

    def score(r):
        span = (datetime.fromisoformat(r[5]) - datetime.fromisoformat(r[6])).total_seconds()
        return (r[3] - r[7]) / max(span, HOUR), r[3]

    popular.sort(key=score, reverse=True)
    due.sort(key=lambda r: r[3], reverse=True)
    small.sort(key=lambda r: (r[9] is not None, r[3]), reverse=True)
    candidates = chain(popular[:30], small[:15], due[:55], popular, due, small)
    return list(dict.fromkeys(r[0] for r in candidates))[:100]


class Pulse:
    """Refresh the leading batch every five minutes of active use, the rest every ten."""
    def __init__(self, store, key):
        self.store, self.key = store, key
        self.lock = threading.Lock()
        self.running = False
        self.next = 0
        self.snapshot = {}
        self.stamp = 0
        self.full_due = 0
        self.subscribers = {}
        self.health = "waiting" if self.key else "offline"
        self.size = 0
        with store._db(True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS public_pulse (vid TEXT, stamp INTEGER, views INTEGER, "
                       "seconds INTEGER, kind TEXT, subs INTEGER, cid TEXT, published TEXT, "
                       "likes INTEGER, comments INTEGER, PRIMARY KEY(vid, stamp))")
            # Earlier sessions only stored view counts. Leave their new fields null.
            columns = {row["name"] for row in db.execute("PRAGMA table_info(public_pulse)")}
            for field in ("likes", "comments"):
                if field not in columns:
                    db.execute(f"ALTER TABLE public_pulse ADD COLUMN {field} INTEGER")
            db.execute("CREATE INDEX IF NOT EXISTS pulse_by_stamp ON public_pulse(stamp)")
        self._restore(int(time.time()))
        if self.stamp and self.key:
            self.health = "cached"

    def status(self):
        with self.lock:
            return dict(state="running" if self.running else self.health,
                        size=self.size, interval=INTERVAL, last=self.stamp)

    def _request(self, now, endpoint, **params):
        if not reserve_call(self.store, "pulse", PULSE_CALLS, now):
            raise _Budget
        return _fetch(self.key, endpoint, **params)

    def _restore(self, now):
        readings = {}
        with self.store._db() as db:
            for record in db.execute("SELECT * FROM public_pulse WHERE stamp BETWEEN ? AND ? ORDER BY stamp",
                                     (now-33*HOUR, now)):
                readings.setdefault(record["vid"], []).append(record)
        self.snapshot = readings
        self.stamp = max((obs[-1]["stamp"] for obs in readings.values()), default=0)

    def read(self, rows, formats, timeline):
        now = int(time.time())
        with self.lock:
            if self.key and not self.running and now >= max(self.next, self.stamp + INTERVAL):
                self.running = True
                self.next = now + INTERVAL
                threading.Thread(target=self._refresh, args=(rows, formats, timeline, now),
                                 daemon=True, name="shortpa-pulse").start()
            return self.snapshot, self.stamp

    def _refresh(self, rows, formats, timeline, now):
        state, found = "delayed", {}
        try:
            ids = prioritize(rows, formats, timeline, now)
            if now < self.full_due:
                ids = ids[:50]
            else:
                self.full_due = now + 2 * INTERVAL
            if not ids:
                state = "waiting"
                return
            interrupted = None
            for i in range(0, len(ids), 50):
                group = ids[i:i+50]
                try:
                    items = self._request(
                        now, "videos", id=",".join(group), maxWidth=720, maxHeight=720,
                        part="snippet,statistics,contentDetails,player,liveStreamingDetails",
                        fields="items(id,snippet(channelId,publishedAt,liveBroadcastContent),"
                        "statistics(viewCount,likeCount,commentCount),"
                        "contentDetails(duration),player(embedWidth,embedHeight),"
                        "liveStreamingDetails(actualStartTime,scheduledStartTime))")
                except (_Budget, OSError, ValueError) as error:
                    # Keep successful batches and skip optional subscriber calls.
                    interrupted = "limited" if isinstance(error, _Budget) else "partial"
                    if not found:
                        state = "limited" if interrupted == "limited" else "delayed"
                        return
                    break
                for item in items:
                    vid, sn = item.get("id"), item.get("snippet") or {}
                    stats = item.get("statistics") or {}
                    views = _count(stats.get("viewCount"))
                    cid = sn.get("channelId", "")
                    seconds, kind = _video_format(item)
                    if (vid in group and seconds > 0 and kind in ("short", "regular")
                            and views is not None and CHANNEL.fullmatch(cid)):
                        found[vid] = (views, seconds, kind, cid, sn.get("publishedAt", ""),
                                      _count(stats.get("likeCount")), _count(stats.get("commentCount")))
            self.subscribers = {c: pair for c, pair in self.subscribers.items() if now-pair[0] < HOUR}
            channels = sorted({v[3] for v in found.values() if v[0] >= 1_000_000} - self.subscribers.keys())
            for i in range(0, 0 if interrupted else len(channels), 50):
                group = channels[i:i+50]
                try:
                    items = self._request(now, "channels", id=",".join(group), part="statistics")
                except (ValueError, OSError, _Budget):
                    break
                for channel in group:
                    self.subscribers[channel] = (now, None)
                for item in items:
                    st = item.get("statistics") or {}
                    if item.get("id") in group and not st.get("hiddenSubscriberCount"):
                        self.subscribers[item["id"]] = (now, _count(st.get("subscriberCount")))
            subs = {c: pair[1] for c, pair in self.subscribers.items()}
            with self.store._db(True) as db:
                db.execute("DELETE FROM public_pulse WHERE stamp<?", (now-33*HOUR,))
                db.executemany("INSERT OR REPLACE INTO public_pulse "
                               "(vid,stamp,views,seconds,kind,subs,cid,published,likes,comments) "
                               "VALUES(?,?,?,?,?,?,?,?,?,?)",
                               [(vid, now, views, seconds, kind, subs.get(cid), cid, pub, likes, comments)
                                for vid, (views, seconds, kind, cid, pub, likes, comments) in found.items()])
            with self.lock:
                self._restore(now)
            state = interrupted or ("ready" if found else "delayed")
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, sqlite3.Error):
            pass  # Continue to serve the scheduled catalog; never log request parameters.
        finally:
            with self.lock:
                self.health = state
                self.size = len(found) if state in ("ready", "partial", "limited") else 0
                self.running = False


def _record_tick(model, vid, points):
    """Keep the last true interval separate from the thinned hourly chart."""
    if len(points) < 2:
        return
    (start, previous), (end, current) = points[-2:]
    span = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    if 0 < span <= 3600:
        ticks = model.setdefault("ticks", {})
        old = ticks.get(vid)
        if not old or (end, start) >= (old[2], old[1]):
            ticks[vid] = [current - previous, start, end]


def refresh_growth(model, url=None):
    """Realign comparisons after a pulse, channel update or URL replaces the latest count."""
    from shortdata import _window_change
    now = model["server_time"]
    cutoff, upper = clock(now - 6*HOUR), clock(now)
    target = url["row"][0] if url else None
    intervals = model.get("window_growth", {})
    windows = [(1, model.setdefault("growth24", {}))]
    windows += [(d, dict(intervals.get(f"{d}d", {}))) for d in (7, 30)]
    model["window_growth"] = {f"{d}d": pairs for d, pairs in windows[1:]}
    for row in model["rows"]:
        vid, end = row[0], row[5]
        ticks = model.get("ticks", {})
        if vid in ticks and ticks[vid][2] != end:
            ticks.pop(vid)
        if not cutoff <= end <= upper:
            ticks.pop(vid, None)
            for _, pairs in windows:
                pairs.pop(vid, None)
            continue
        samples = dict(model["timeline"].get(vid, ()))
        if vid == target and row[14] == url["row"][14]:
            samples.update(url.get("recent", ()))
        samples.update({row[6]: row[7], end: row[3]})
        points = sorted((t, n) for t, n in samples.items() if t <= end)
        _record_tick(model, vid, points)
        if len(points) < 2:
            for _, pairs in windows:
                pairs.pop(vid, None)
            continue
        for days, pairs in windows:
            old = pairs.get(vid)
            if old and old[2] == end:
                continue
            pairs.pop(vid, None)
            # An old archive result can have a better baseline than a thinned chart.
            # Recover the actual counter only when its endpoint is still present.
            basis = points
            if old and old[2] in samples and old[1] not in samples:
                previous = samples[old[2]] - old[0]
                if previous >= 0 and old[1] < end:
                    basis = sorted([*points, (old[1], previous)])
            change = _window_change(basis, days)
            if change:
                pairs[vid] = change


def merge_pulse(model, snapshot, archive_growth, now):
    """Copy on write: never change the Streamlit cache or another member's rows."""
    rows = list(model["rows"])
    timeline, formats = model["timeline"], model["video_formats"]
    cutoff, upper = clock(now - 6*HOUR), clock(now)
    growth = {r[0]: archive_growth[r[0]] for r in rows
              if r[0] in archive_growth and cutoff <= archive_growth[r[0]][2] <= upper}
    for i, row in enumerate(rows):
        vid = row[0]
        readings = [r for r in snapshot.get(vid, ()) if now - 33*HOUR <= r["stamp"] <= now]
        if not readings:
            continue
        latest = readings[-1]
        points = dict(timeline.get(vid, ()))
        points.update({row[6]: row[7], row[5]: row[3]})
        points.update({clock(r["stamp"]): r["views"] for r in readings})
        points = sorted(points.items())
        end, views = points[-1]
        _record_tick(model, vid, points)
        if end > row[5]:
            r = rows[i] = list(row)
            r[3:6] = [views, latest["seconds"], end]
            r[6:8] = list(points[0])
            if views >= 1_000_000:
                r[9] = latest["subs"]
            r[10], r[14] = latest["published"] or row[10], latest["cid"]
            r[11:13] = [latest[k] if k in latest.keys() else None for k in ("likes", "comments")]
            formats[vid] = [latest["seconds"], latest["kind"]]
            growth.pop(vid, None)
        if cutoff <= end <= upper:
            change = _day_change(points)
            _keep_closest(growth, vid, change)
        if len(points) >= 3:
            timeline[vid] = compact_timeline(points)
    model["rows"], model["growth24"] = rows, growth


def _keep_closest(growth, vid, change):
    """The full archive may have a more precise baseline than the reduced chart."""
    if not change:
        return
    def error(pair):
        span = datetime.fromisoformat(pair[2]) - datetime.fromisoformat(pair[1])
        return abs(span.total_seconds() - 86400)
    old = growth.get(vid)
    if not old or change[2] > old[2] or (change[2] == old[2] and error(change) < error(old)):
        growth[vid] = change


def watched_channels(model):
    """Resolve older name-only bookmarks only when there is a single matching channel."""
    names = model["marks"]["c"][:20]
    choices = {name: set() for name in names}
    for r in chain(model["rows"], model.get("live", ())):
        if r[2] in choices:
            cid = r[14] or model["channel_map"].get(r[0], "")
            if CHANNEL.fullmatch(cid):
                choices[r[2]].add(cid)
    result = {}
    for name, ids in choices.items():
        cid = model["watch_ids"].get(name) or (next(iter(ids)) if len(ids) == 1 else "")
        if CHANNEL.fullmatch(cid):
            result[cid] = name
    return result


def with_first_day(timeline, ordered, published):
    """Keep at most one extra observed point for the creator's posting-hour comparison."""
    try:
        pub = datetime.fromisoformat(published.replace("Z", "+00:00"))
        if pub.tzinfo is None:
            return timeline
        target = pub.timestamp() + 24 * HOUR
        def distance(pair):
            return abs(datetime.fromisoformat(pair[0]).replace(tzinfo=KST).timestamp() - target)
        closest = min(ordered, key=distance)
        if distance(closest) <= 2 * HOUR and closest not in timeline:
            return sorted([*timeline, closest])
    except (AttributeError, ValueError, OverflowError, OSError):
        pass
    return timeline


def append_uploads(model, channels, uploads, store):
    """Only merge public uploads of this member's bookmarks, never other members' feeds."""
    model["watched"] = channels
    model["watch_stamp"] = max((v["stamp"] for c, v in uploads.items() if c in channels), default="")
    if not uploads:
        return
    rows = list(model["rows"])
    positions = {row[0]: i for i, row in enumerate(rows)}
    # Preserve a first-day comparison while the public feed still lists the clip.
    cutoff = clock(model["server_time"] - 7*24*HOUR)
    with store._db(True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS public_uploads(vid TEXT, stamp TEXT, views INTEGER, PRIMARY KEY(vid,stamp))")
        db.execute("DELETE FROM public_uploads WHERE stamp<?", (cutoff,))
        for cid, batch in uploads.items():
            if cid not in channels:
                continue
            stamp = batch["stamp"]
            for vid, title, views, seconds, published, kind, *counts in batch["videos"]:
                db.execute("INSERT OR IGNORE INTO public_uploads VALUES (?,?,?)", (vid, stamp, views))
                i = positions.get(vid)
                if i is None:
                    i = positions[vid] = len(rows)
                    rows.append([vid, title, channels[cid], views, seconds, stamp, stamp, views, "",
                                 None, published, None, None, "", cid])
                row = rows[i] = list(rows[i])
                points = dict(db.execute("SELECT stamp,views FROM public_uploads WHERE vid=?", (vid,)))
                points.update(model["timeline"].get(vid, ()))
                points.update({row[6]: row[7], row[5]: row[3]})
                if stamp >= row[5]:
                    # A cached six-field feed has no interaction counts.
                    if stamp > row[5] or views != row[3] or counts:
                        row[11:13] = [_count(n) for n in counts] if len(counts) == 2 else [None, None]
                    row[3:6] = [views, seconds, stamp]
                    points[stamp] = views
                    model["video_formats"][vid] = [seconds, kind]
                ordered = sorted(points.items())
                _record_tick(model, vid, ordered)
                row[6:8] = list(ordered[0])
                timeline = compact_timeline(ordered)
                if (model.get("creator_channel") or {}).get("cid") == cid and published:
                    timeline = with_first_day(timeline, ordered, published)
                model["timeline"][vid] = timeline
                change = _day_change(ordered)
                if change and change[2] >= clock(model["server_time"] - 6*HOUR):
                    _keep_closest(model["growth24"], vid, change)
                elif stamp > model["growth24"].get(vid, (0, "", ""))[2]:
                    model["growth24"].pop(vid, None)
    model["rows"] = rows
    model["count"] = len(rows)
