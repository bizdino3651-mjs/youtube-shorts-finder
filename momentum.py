"""ShortPa's shared, bounded public-video refresh and measured growth windows."""
from datetime import datetime
from itertools import chain
import sqlite3
import threading
import time

from channel_stats import CHANNEL, FORMAT, _video_format
from shortdata import KST, VIDEO_ID, _count, _day_change, _fetch, compact_timeline

HOUR = 3600
INTERVAL = 600
SPIKE = 10_000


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
    """One shared refresh per ten minutes of active use. Never block the UI on HTTP."""
    def __init__(self, store, key):
        self.store, self.key = store, key
        self.lock = threading.Lock()
        self.running = False
        self.next = 0
        self.snapshot = {}
        self.stamp = 0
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

    def _restore(self, now):
        readings = {}
        with self.store._db() as db:
            for record in db.execute("SELECT * FROM public_pulse WHERE stamp>=? ORDER BY stamp", (now-33*HOUR,)):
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
        try:
            ids = prioritize(rows, formats, timeline, now)
            found = {}
            for i in range(0, len(ids), 50):
                group = ids[i:i+50]
                items = _fetch(self.key, "videos", id=",".join(group), maxWidth=720, maxHeight=720,
                               part="snippet,statistics,contentDetails,player,liveStreamingDetails",
                               fields="items(id,snippet(channelId,publishedAt,liveBroadcastContent),"
                               "statistics(viewCount,likeCount,commentCount),"
                               "contentDetails(duration),player(embedWidth,embedHeight),"
                               "liveStreamingDetails(actualStartTime,scheduledStartTime))")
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
            subs = {}
            channels = sorted({v[3] for v in found.values() if v[0] >= 1_000_000})
            for i in range(0, len(channels), 50):
                try:
                    items = _fetch(self.key, "channels", id=",".join(channels[i:i+50]), part="statistics")
                except ValueError:
                    break
                for item in items:
                    st = item.get("statistics") or {}
                    if not st.get("hiddenSubscriberCount") and str(st.get("subscriberCount", "")).isdecimal():
                        subs[item["id"]] = int(st["subscriberCount"])
            with self.store._db(True) as db:
                db.execute("DELETE FROM public_pulse WHERE stamp<?", (now-33*HOUR,))
                db.executemany("INSERT OR REPLACE INTO public_pulse "
                               "(vid,stamp,views,seconds,kind,subs,cid,published,likes,comments) "
                               "VALUES(?,?,?,?,?,?,?,?,?,?)",
                               [(vid, now, views, seconds, kind, subs.get(cid), cid, pub, likes, comments)
                                for vid, (views, seconds, kind, cid, pub, likes, comments) in found.items()])
            with self.lock:
                self._restore(now)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, sqlite3.Error):
            pass  # Continue to serve the scheduled catalog; never log request parameters.
        finally:
            with self.lock:
                self.running = False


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


def append_uploads(model, channels, uploads, store):
    """Only merge public uploads of this member's bookmarks, never other members' feeds."""
    model["watched"] = channels
    model["watch_stamp"] = max((v["stamp"] for c, v in uploads.items() if c in channels), default="")
    if not uploads:
        return
    rows = list(model["rows"])
    positions = {row[0]: i for i, row in enumerate(rows)}
    cutoff = clock(model["server_time"] - 33*HOUR)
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
                row[6:8] = list(ordered[0])
                model["timeline"][vid] = compact_timeline(ordered)
                change = _day_change(ordered)
                if change and change[2] >= clock(model["server_time"] - 6*HOUR):
                    _keep_closest(model["growth24"], vid, change)
                elif stamp > model["growth24"].get(vid, (0, "", ""))[2]:
                    model["growth24"].pop(vid, None)
    model["rows"] = rows
    model["count"] = len(rows)
