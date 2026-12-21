"""Private search cache, video archive and daily YouTube budgets for 숏파."""
import hmac
import json
import re
import time
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from shortdata import SearchQuotaError, VIDEO_ID

try:
    _PACIFIC = ZoneInfo("America/Los_Angeles")
except ZoneInfoNotFoundError:
    _PACIFIC = None

_DAY = 86400
_BUDGET = (36, 8)  # member search, scheduled refresh
_DRAMA = ("드라마 명장면 #shorts", "relevance", 90, False, "KR")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS search_secret (id INTEGER PRIMARY KEY, salt BLOB NOT NULL);
INSERT OR IGNORE INTO search_secret VALUES(1,randomblob(32));
CREATE TABLE IF NOT EXISTS search_cache (key BLOB PRIMARY KEY, stamp INTEGER, data TEXT);
CREATE INDEX IF NOT EXISTS search_cache_time ON search_cache(stamp);
CREATE TABLE IF NOT EXISTS search_videos (vid TEXT PRIMARY KEY, stamp INTEGER, data TEXT);
CREATE INDEX IF NOT EXISTS search_video_time ON search_videos(stamp);
CREATE TABLE IF NOT EXISTS search_votes (
    term TEXT, member BLOB, day INTEGER, filters TEXT, stamp INTEGER,
    PRIMARY KEY(term,member,day)
);
CREATE INDEX IF NOT EXISTS search_voter_day ON search_votes(day,member);
CREATE INDEX IF NOT EXISTS search_vote_time ON search_votes(stamp);
CREATE TABLE IF NOT EXISTS search_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT, key BLOB, term TEXT, day TEXT,
    background INTEGER, stamp INTEGER, busy INTEGER
);
CREATE INDEX IF NOT EXISTS search_call_time ON search_calls(stamp);
CREATE TABLE IF NOT EXISTS search_pause (id INTEGER PRIMARY KEY, day TEXT NOT NULL);
"""
_RETENTION = (("search_cache", 28), ("search_videos", 28), ("search_votes", 7), ("search_calls", 2))
_POPULAR = """
    SELECT term FROM search_votes GROUP BY term
    HAVING COUNT(DISTINCT member)>=3
"""


def _pacific_day(now):
    dt = datetime.fromtimestamp(now, timezone.utc)
    if _PACIFIC:
        return dt.astimezone(_PACIFIC).date().isoformat()
    # Modern US rules when the host has no IANA zone data.
    march = datetime(dt.year, 3, 8, 10, tzinfo=timezone.utc)
    november = datetime(dt.year, 11, 1, 9, tzinfo=timezone.utc)
    start = march + timedelta(days=6 - march.weekday())
    end = november + timedelta(days=6 - november.weekday())
    return (dt - timedelta(hours=7 if start <= dt < end else 8)).date().isoformat()


def _topic(query):
    # Never use contact details, links or account handles for automatic searches.
    value = unicodedata.normalize("NFKC", query)
    if re.search(r"[@:/\\]|\.\s*[^\s.]|(?:\d[\W_]*){7}|\bwww\b", value):
        return ""
    return query


def _next_cleanup(db, now):
    # Indexed minimum timestamps. Check at least hourly for other app instances.
    deadline = now + 3600
    for table, days in _RETENTION:
        stamp = db.execute(f"SELECT min(stamp) FROM {table}").fetchone()[0]
        if stamp is not None:
            deadline = min(deadline, stamp + days * _DAY)
    return deadline


def _remaining(db, now, background):
    if db.execute("SELECT 1 FROM search_pause WHERE day=?", (_pacific_day(now),)).fetchone():
        return 0
    used = db.execute("SELECT count(*) FROM search_calls WHERE day=? AND background=?",
                      (_pacific_day(now), background)).fetchone()[0]
    return max(0, _BUDGET[background] - used)


def _clean(rows):
    if not isinstance(rows, (list, tuple)) or len(rows) > 50:
        raise ValueError("검색 응답을 확인해 주세요.")
    result = {}
    for raw in rows:
        if not isinstance(raw, (list, tuple)) or len(raw) != 15 or not VIDEO_ID.fullmatch(raw[0]):
            raise ValueError("동영상 정보를 확인해 주세요.")
        row = list(raw)
        row[8] = ""
        if len(json.dumps(row, ensure_ascii=False, allow_nan=False)) > 8192:
            raise ValueError("동영상 정보가 너무 깁니다.")
        result[row[0]] = row
    return list(result.values())


def _reply(cache, query, now, fallback="catalog", source=None):
    if cache is None or cache["stamp"] <= now - 28 * _DAY:
        return dict(rows=[], source=fallback, stamp=0)
    rows = json.loads(cache["data"])
    for row in rows:
        row[8] = query
    source = source or ("cache" if cache["stamp"] > now - 6 * 3600 else "stale")
    return dict(rows=rows, source=source, stamp=cache["stamp"])


def refresh_popular(reference):
    # Only the app's private database contains votes. Never export them to GitHub.
    while True:
        engine = reference()
        if engine is None:
            return
        try:
            engine.refresh_drama(engine.fetch)
        except Exception:
            print("드라마 검색을 다음 주기에 다시 시도합니다.")
        try:
            engine.refresh_one(engine.fetch)
        except Exception:
            # Do not expose private queries, credentials or network errors in logs.
            print("인기 검색어 수집을 다음 주기에 다시 시도합니다.")
        del engine
        threading.Event().wait(1800)


class SearchStore:
    def __init__(self, store):
        self.store = store
        with store._db() as db:
            db.executescript(_SCHEMA)
            self._salt = db.execute("SELECT salt FROM search_secret WHERE id=1").fetchone()[0]
        self._schedule = (0, 0)
        self._cleanup(int(time.time()))

    def _cleanup(self, now):
        checked, deadline = self._schedule
        if checked <= now < deadline:
            return
        with self.store._db() as db:
            deadline = _next_cleanup(db, now)
        if deadline <= now:
            with self.store._db(True) as db:
                db.execute("PRAGMA secure_delete=ON")
                for table, days in _RETENTION:
                    db.execute(f"DELETE FROM {table} WHERE stamp<=?", (now - days * _DAY,))
                deadline = _next_cleanup(db, now)
        self._schedule = (now, deadline)

    def _token(self, text):
        return hmac.digest(self._salt, text.encode("utf-8"), "sha256")

    def _key(self, term, filters):
        return self._token("query:" + json.dumps([term, filters]))

    def refresh_drama(self, fetch):
        # Use the shared scheduled budget and 24h cooldown, never a member vote.
        return self.request(None, *_DRAMA, fetch, background=True)

    def drama_results(self):
        # Read only the curated public query. Never run a search on a page view.
        now = int(time.time())
        key = self._key(_DRAMA[0].casefold(), json.dumps(_DRAMA[1:]))
        with self.store._db() as db:
            cache = db.execute("SELECT * FROM search_cache WHERE key=?", (key,)).fetchone()
        return _reply(cache, "", now)

    def paused(self):
        with self.store._db() as db:
            return bool(db.execute("SELECT 1 FROM search_pause WHERE day=?",
                                   (_pacific_day(time.time()),)).fetchone())

    def _vote(self, db, user, topic, filters, now):
        member = self._token("member:" + unicodedata.normalize("NFC", user.strip().casefold()))
        day = (now + 9 * 3600) // _DAY
        # One vote per account, topic and Korean calendar day. Bound offline traffic too.
        db.execute("""INSERT INTO search_votes(term,member,day,filters,stamp)
                      SELECT ?,?,?,?,?
                      WHERE (SELECT count(*) FROM search_votes WHERE day=? AND member=?)<128
                        AND (SELECT count(*) FROM search_votes WHERE day=?)<4096
                      ON CONFLICT(term,member,day) DO UPDATE SET
                          filters=excluded.filters,stamp=excluded.stamp""",
                   (topic, member, day, filters, now, day, member, day))

    def request(self, user, query, order, days, longform, region, fetch=None, *, background=False):
        if (not isinstance(query, str) or not query.strip() or len(query) > 100
                or order not in ("relevance", "date", "viewCount")
                or (days is not None and (type(days) is not int or not 0 <= days <= 3650))
                or type(longform) is not bool or not isinstance(region, str)
                or not re.fullmatch("[A-Z]{2}", region)):
            raise ValueError("검색어와 검색 조건을 확인해 주세요.")
        term = unicodedata.normalize("NFC", " ".join(query.split()).casefold())
        topic = _topic(term)
        filters = json.dumps([order, days, longform, region])
        key = self._key(term, filters)
        background = bool(background)
        own_query = "" if background else query
        self._cleanup(int(time.time()))
        with self.store._db(True) as db:
            now = int(time.time())
            if not background and topic and isinstance(user, str) and user.strip():
                self._vote(db, user, topic, filters, now)
            cache = db.execute("SELECT * FROM search_cache WHERE key=?", (key,)).fetchone()
            if fetch is None or (cache and cache["stamp"] > now - 6 * 3600):
                return _reply(cache, own_query, now)
            # Reserve before leaving the transaction. Abandoned calls expire after 90s.
            active = dict(db.execute("SELECT key,id FROM search_calls WHERE busy=1 AND stamp>?",
                                     (now - 90,)).fetchall())
            waiting = active.get(key)
            if waiting is None:
                if len(active) >= 4 or not _remaining(db, now, background):
                    return _reply(cache, own_query, now, "limited")
                if background and (not topic or db.execute(
                        "SELECT 1 FROM search_calls WHERE term=? AND stamp>?", (topic, now - _DAY)
                ).fetchone()):
                    return _reply(cache, own_query, now)
                requested_day = _pacific_day(now)
                call = db.execute("INSERT INTO search_calls(key,term,day,background,stamp,busy) "
                                  "VALUES(?,?,?,?,?,1)",
                                  (key, topic, requested_day, background, now)).lastrowid

        if waiting is not None:
            return self._wait(waiting, key, own_query)
        exhausted = False
        try:
            rows = _clean(fetch(query, order, days, longform, region))
        except SearchQuotaError:
            exhausted, rows = True, None
        except Exception:
            # A failed network request still consumes a search. Never expose its body.
            rows = None
        now = int(time.time())
        with self.store._db(True) as db:
            db.execute("UPDATE search_calls SET busy=0 WHERE id=?", (call,))
            if exhausted:
                db.execute("UPDATE search_calls SET term='' WHERE id=?", (call,))
                db.execute("INSERT OR REPLACE INTO search_pause VALUES (1,?)", (requested_day,))
                return _reply(cache, own_query, now, "limited")
            if rows is None:
                return _reply(cache, own_query, now)
            data = json.dumps(rows, ensure_ascii=False)
            db.execute("INSERT OR REPLACE INTO search_cache VALUES(?,?,?)", (key, now, data))
            db.executemany("INSERT OR REPLACE INTO search_videos VALUES(?,?,?)",
                           [(r[0], now, json.dumps(r, ensure_ascii=False)) for r in rows])
        return _reply(dict(stamp=now, data=data), own_query, now, source="youtube")

    def _wait(self, call, key, query):
        # No SQLite transaction stays open during the wait or the network call.
        deadline = time.monotonic() + 40
        while True:
            with self.store._db() as db:
                busy = db.execute("SELECT busy FROM search_calls WHERE id=?", (call,)).fetchone()
                if not busy or not busy[0] or time.monotonic() >= deadline:
                    cache = db.execute("SELECT * FROM search_cache WHERE key=?", (key,)).fetchone()
                    return _reply(cache, query, int(time.time()), "limited" if busy and busy[0] else "catalog")
            time.sleep(0.1)

    def recent(self, limit=300):
        self._cleanup(int(time.time()))
        with self.store._db() as db:
            recent = db.execute("SELECT data FROM search_videos ORDER BY stamp DESC,rowid DESC LIMIT ?",
                                (max(0, min(1000, int(limit))),))
            return [json.loads(r[0]) for r in recent]

    def refresh_one(self, fetch):
        now = int(time.time())
        self._cleanup(now)
        with self.store._db() as db:
            if fetch is None or not _remaining(db, now, True):
                return None
            best = db.execute(_POPULAR + """
                AND term NOT IN (SELECT term FROM search_calls WHERE stamp>?)
                ORDER BY COUNT(DISTINCT member) DESC,COUNT(*) DESC,MAX(stamp) DESC,term LIMIT 1
            """, (now - _DAY,)).fetchone()
            if not best:
                return None
            filters = db.execute("""SELECT filters FROM search_votes WHERE term=? GROUP BY filters
                ORDER BY COUNT(DISTINCT member) DESC,COUNT(*) DESC,MAX(stamp) DESC,filters LIMIT 1
            """, (best[0],)).fetchone()[0]
        return self.request(None, best[0], *json.loads(filters), fetch, background=True)

    def stats(self):
        now = int(time.time())
        self._cleanup(now)
        with self.store._db() as db:
            return dict(videos=db.execute("SELECT count(*) FROM search_videos").fetchone()[0],
                        popular=db.execute("SELECT count(*) FROM (" + _POPULAR + ")").fetchone()[0],
                        remaining=_remaining(db, now, False))
