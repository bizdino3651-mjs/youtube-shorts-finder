"""Opt-in, 24-hour public video observations. Shared local observation tables."""
from datetime import datetime
from hashlib import sha256
import sqlite3
import threading
import time
import weakref

from channel_stats import CHANNEL, FORMAT
from shortdata import VIDEO_ID, KST
from video_lookup import _Limit, _public, _videos

HOUR, DAY, GRACE = 3600, 86400, 600
MAX_ACTOR, MAX_VIDEOS = 5, 50
SLOTS = DAY // HOUR


class Watch24:
    def __init__(self, store, key, scope="shortpa"):
        self.store, self.key, self.scope = store, key, scope
        with store._db(True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS public_short_ticks "
                       "(vid TEXT, cid TEXT, stamp TEXT, views INTEGER, PRIMARY KEY(vid,cid,stamp))")
            db.execute("CREATE TABLE IF NOT EXISTS shortpa_watch24 (actor TEXT NOT NULL, vid TEXT NOT NULL,"
                       "cid TEXT NOT NULL, started INTEGER, next_at INTEGER, checked INTEGER,"
                       "status TEXT, PRIMARY KEY(actor,vid))")
            db.execute("CREATE INDEX IF NOT EXISTS watch24_due ON shortpa_watch24(next_at)")
            # Public ticks also include manual reports and other subscribers.
            # Keep a waterline per subscription rather than counting these ticks.
            db.execute("CREATE TABLE IF NOT EXISTS shortpa_watch24_progress ("
                       "actor TEXT NOT NULL, vid TEXT NOT NULL, last_slot INTEGER NOT NULL,"
                       "captured INTEGER NOT NULL, unknown INTEGER NOT NULL, last_status TEXT NOT NULL,"
                       "PRIMARY KEY(actor,vid), FOREIGN KEY(actor,vid) REFERENCES shortpa_watch24(actor,vid)"
                       " ON DELETE CASCADE)")
            # An old job proves at most its latest successful reading. Leave
            # older slots unverified; never infer success from a shared video.
            legacy = db.execute("SELECT w.actor,w.vid,started,next_at,checked,status FROM shortpa_watch24 w "
                                "LEFT JOIN shortpa_watch24_progress p USING(actor,vid) WHERE p.actor IS NULL").fetchall()
            for owner, vid, start, due, checked, status in legacy:
                known = min(SLOTS, max(0, (checked-start)//HOUR)) if checked else 0
                slot = SLOTS if status == "done" else min(SLOTS, max(known, (due-start)//HOUR - 1))
                captured = int(known > 0)
                failed = int(status in ("limited", "delayed", "unavailable") and slot > known)
                last = status if status != "done" else ("ok" if known == SLOTS else "unknown")
                db.execute("INSERT INTO shortpa_watch24_progress VALUES(?,?,?,?,?,?)",
                           (owner, vid, slot, captured, slot-captured-failed, last))

    def _actor(self, actor):
        if not isinstance(actor, str) or not actor.strip():
            raise ValueError("로그인 후 이용해 주세요.")
        return sha256((self.scope + "|" + actor).encode()).hexdigest()

    def start(self, actor, vid, cid, now):
        actor, now = self._actor(actor), int(now)
        if not self.key:
            raise ValueError("현재 공개 조회수를 확인할 수 없습니다.")
        if not isinstance(vid, str) or not VIDEO_ID.fullmatch(vid) or not isinstance(cid, str) or not CHANNEL.fullmatch(cid):
            raise ValueError("공개 쇼츠를 먼저 분석해 주세요.")
        with self.store._db(True) as db:
            active = db.execute("SELECT actor,vid FROM shortpa_watch24 WHERE started>=? AND status NOT IN "
                                "('done','unavailable')", (now-DAY-GRACE,)).fetchall()
            if any(a == actor and v == vid for a, v in active):
                return
            if sum(a == actor for a, _ in active) >= MAX_ACTOR:
                raise ValueError("24시간 추적은 한 번에 5편까지 가능합니다.")
            if len({v for _, v in active} | {vid}) > MAX_VIDEOS:
                raise ValueError("추적 가능한 영상 수를 초과했습니다. 잠시 후 다시 시도해 주세요.")
            db.execute("INSERT OR REPLACE INTO shortpa_watch24 VALUES(?,?,?,?,?,0,'waiting')",
                       (actor, vid, cid, now, now+HOUR))
            db.execute("INSERT OR REPLACE INTO shortpa_watch24_progress VALUES(?,?,0,0,0,'waiting')", (actor, vid))

    def stop(self, actor, vid):
        with self.store._db(True) as db:
            db.execute("DELETE FROM shortpa_watch24 WHERE actor=? AND vid=?", (self._actor(actor), vid))

    def list_for(self, actor, now):
        with self.store._db() as db:
            rows = db.execute("SELECT vid,started,next_at,checked,status,last_slot,captured,unknown,last_status "
                              "FROM shortpa_watch24 JOIN shortpa_watch24_progress USING(actor,vid) "
                              "WHERE actor=? AND started>? ORDER BY started DESC",
                              (self._actor(actor), int(now)-2*DAY)).fetchall()
        result = []
        for vid, started, due, checked, status, slot, captured, unknown, last in rows:
            if int(now) > started+DAY+GRACE and status != "unavailable":
                status = "done"
            # A due slot can still be claimed during its hour. The final one
            # stays open only for GRACE. Unavailable videos have no more polls.
            closed = SLOTS if status in ("done", "unavailable") else max(
                slot, min(SLOTS-1, (int(now)-started)//HOUR - 1))
            if closed > slot and status != "unavailable":
                last = "missed"
            result.append(dict(vid=vid, started=started, until=started+DAY, next_at=due,
                               checked=checked, status=status, captured=captured, unknown=unknown,
                               missed=closed-captured-unknown, remaining=SLOTS-closed, last_status=last))
        return result

    def run_due(self, now):
        """One batch for up to 50 IDs. Reserve first, never invent missed points."""
        now = int(now)
        if not self.key:
            return 0
        with self.store._db(True) as db:
            db.execute("DELETE FROM shortpa_watch24 WHERE started<=?", (now-2*DAY,))
            db.execute("UPDATE shortpa_watch24 SET status='done' WHERE started<? AND status NOT IN "
                       "('done','unavailable')", (now-DAY-GRACE,))
            due = db.execute("SELECT actor,vid,cid,started FROM shortpa_watch24 WHERE next_at<=? "
                             "AND status NOT IN ('done','unavailable') ORDER BY next_at", (now,)).fetchall()
            if not due:
                return 0
            # A short lease also handles an interrupted or overlapping runner.
            db.execute("UPDATE shortpa_watch24 SET next_at=? WHERE next_at<=? AND status NOT IN "
                       "('done','unavailable')", (now+300, now))
        ids = list(dict.fromkeys(r[1] for r in due))
        observed, error = {}, ""
        stamp = datetime.fromtimestamp(now, KST).strftime(FORMAT)
        try:
            for item in _videos(self.key, ids, self.store):
                if item.get("id") not in ids:
                    continue
                entry = _public(item, stamp)
                if entry:
                    observed[item["id"]] = entry[0]
        except _Limit:
            error = "limited"
        except Exception:
            error = "delayed"
        written = set()
        cutoff = datetime.fromtimestamp(now - 28*DAY, KST).strftime(FORMAT)
        with self.store._db(True) as db:
            db.execute("DELETE FROM public_short_ticks WHERE stamp<=?", (cutoff,))
            for owner, vid, cid, start in due:
                row = observed.get(vid)
                valid = not error and row is not None and row[14] == cid
                outcome = error or ("ok" if valid else "unavailable")
                status = outcome
                slot = min(SLOTS, (now-start)//HOUR)
                scheduled = start + (slot + 1)*HOUR
                if now >= start+DAY and status != "unavailable":
                    status = "done"
                changed = db.execute("UPDATE shortpa_watch24 SET next_at=?, status=?, checked="
                                     "CASE WHEN ? THEN ? ELSE checked END "
                                     "WHERE actor=? AND vid=? AND started=? AND next_at=?",
                                     (min(scheduled, start+DAY), status, int(valid), now,
                                      owner, vid, start, now+300))
                if not changed.rowcount:
                    continue
                # Advance only after the original lease was confirmed, in the
                # same transaction as the tick. Replays cannot increase coverage.
                progress = db.execute("UPDATE shortpa_watch24_progress SET last_slot=?,"
                                      "captured=captured+?,last_status=? "
                                      "WHERE actor=? AND vid=? AND last_slot<?",
                                      (slot, int(valid), outcome, owner, vid, slot))
                if progress.rowcount and valid and vid not in written:
                    db.execute("INSERT OR REPLACE INTO public_short_ticks VALUES(?,?,?,?)",
                               (vid,cid,stamp,row[3]))
                    written.add(vid)
        return len(written)


def _poll(ref):
    while True:
        worker = ref()
        if worker is None:
            return
        try:
            worker.run_due(time.time())
        except (sqlite3.Error, OSError):
            pass
        finally:
            del worker
        time.sleep(60)


def launch(store, key, scope):
    worker = Watch24(store, key, scope)
    if key:
        threading.Thread(target=_poll, args=(weakref.ref(worker),), daemon=True,
                         name="shortpa-watch24").start()
    return worker
