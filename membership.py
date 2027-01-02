"""숏파 체험용 회원·이용권 저장소. 관리자 권한은 호출하는 앱에서 확인한다."""
import calendar
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


PRICE = 9_900
KST = timezone(timedelta(hours=9))
_ROUNDS = 600_000
_STATES = ("pending", "approved", "suspended")
_PLANS = ("week", "month", "year", "lifetime")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    name TEXT PRIMARY KEY, salt BLOB NOT NULL, digest BLOB NOT NULL, rounds INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','approved','suspended')),
    expires INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL,
    plan TEXT NOT NULL DEFAULT '', trial_due INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pass_grants (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL REFERENCES members(name),
    plan TEXT NOT NULL, created INTEGER NOT NULL, previous_state TEXT NOT NULL,
    previous_plan TEXT NOT NULL, previous_expires INTEGER NOT NULL, expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS grants_by_member ON pass_grants(name,id);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS by_attempt_name ON attempts(name);
CREATE INDEX IF NOT EXISTS by_attempt_time ON attempts(created);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL REFERENCES members(name),
    amount INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending'
    CHECK(state IN ('pending','confirmed','rejected')),
    created INTEGER NOT NULL, expires INTEGER NOT NULL DEFAULT 0, resolved INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS single_request ON payments(name) WHERE state='pending';
CREATE INDEX IF NOT EXISTS by_member ON payments(name,id);
CREATE TABLE IF NOT EXISTS marks (
    name TEXT, kind TEXT, val TEXT, PRIMARY KEY(name,kind,val)
);
CREATE TABLE IF NOT EXISTS watch_ids (
    name TEXT, channel TEXT, cid TEXT, PRIMARY KEY(name,channel)
);
CREATE TABLE IF NOT EXISTS creator_channels (
    name TEXT PRIMARY KEY NOT NULL, cid TEXT NOT NULL CHECK(length(cid)=24 AND substr(cid,1,2)='UC'
        AND cid NOT GLOB '*[^A-Za-z0-9_-]*'), title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 200)
);
CREATE TABLE IF NOT EXISTS news_reads (
    name TEXT, token TEXT, stamp INTEGER, PRIMARY KEY(name,token)
);
CREATE TABLE IF NOT EXISTS favorites (
    name TEXT NOT NULL REFERENCES members(name), video_id TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY(name,video_id)
);
"""

# Check both the upgrade snapshot and the account at the time of its first visit.
_NEVER_GRANTED = """
    state='approved' AND plan='' AND expires=0
    AND NOT EXISTS (SELECT 1 FROM pass_grants WHERE name=members.name)
    AND NOT EXISTS (SELECT 1 FROM payments WHERE name=members.name AND state='confirmed')
"""


def _name(value):
    value = unicodedata.normalize("NFC", str(value or "").strip()).lower()
    if not re.fullmatch(r"[a-z0-9가-힣_]{3,24}", value):
        raise ValueError("아이디는 한글, 영문, 숫자, 밑줄로 3~24자까지 입력해 주세요.")
    if value in {"admin", "administrator", "관리자"}:
        raise ValueError("다른 아이디를 사용해 주세요.")
    return value


def _digest(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)


def _next_month(start):
    t = datetime.fromtimestamp(start, KST)
    year, month = t.year + (t.month == 12), t.month % 12 + 1
    day = min(t.day, calendar.monthrange(year, month)[1])
    return int(t.replace(year=year, month=month, day=day).timestamp())


def _grant_expiry(start, plan):
    if plan == "week":
        return start + 7 * 86400
    if plan == "month":
        return _next_month(start)
    if plan == "year":
        t = datetime.fromtimestamp(start, KST)
        day = min(t.day, calendar.monthrange(t.year + 1, t.month)[1])
        return int(t.replace(year=t.year + 1, day=day).timestamp())
    if plan == "lifetime":
        return 0
    raise ValueError("올바른 이용권을 선택해 주세요.")


def _status(row, now):
    if row is None:
        raise ValueError("회원 정보를 찾을 수 없습니다. 다시 로그인해 주세요.")
    valid = row["plan"] == "lifetime" or row["expires"] > now
    return dict(name=row["name"], state=row["state"], expires=row["expires"],
                plan=row["plan"], active=row["state"] == "approved" and valid)


def _member(db, name):
    row = db.execute("SELECT name,state,expires,plan FROM members WHERE name=?", (name,)).fetchone()
    return _status(row, int(time.time()))


def _member_with_trial(db, name):
    user = _member(db, name)
    trial = db.execute("SELECT created,expires FROM pass_grants WHERE name=? "
                       "AND plan='week' AND previous_state IN ('new','catchup') "
                       "ORDER BY id LIMIT 1", (name,)).fetchone()
    if trial:
        user.update(trial_start=trial["created"], trial_end=trial["expires"])
    return user


def _record_trial(db, name, now, expires, source):
    db.execute("INSERT INTO pass_grants(name,plan,created,previous_state,previous_plan,"
               "previous_expires,expires) VALUES(?, 'week', ?, ?, '', 0, ?)",
               (name, now, source, expires))


class Store:
    """File-backed SQLite store shared across app sessions on one host."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(_SCHEMA)
        # Use a separate lock since executescript commits the current transaction.
        with self._db(True) as db:
            columns = {col["name"] for col in db.execute("PRAGMA table_info(members)")}
            if "plan" not in columns:
                db.execute("ALTER TABLE members ADD COLUMN plan TEXT NOT NULL DEFAULT ''")
                db.execute("UPDATE members SET plan='month' WHERE expires>0")
            if "trial_due" not in columns:
                db.execute("ALTER TABLE members ADD COLUMN trial_due INTEGER NOT NULL DEFAULT 0")
                db.execute("UPDATE members SET trial_due=1 WHERE " + _NEVER_GRANTED)

    @contextmanager
    def _db(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()


    def set_creator_channel(self, name, channel):
        """One private preference per account. @owner is a separate, reserved principal."""
        with self._db(True) as db:
            # An external lookup may have taken some time. Recheck on the write lock.
            if name != "@owner" and not _member(db, name)["active"]:
                raise ValueError("사용 가능한 이용권이 필요합니다.")
            if channel is None:
                db.execute("DELETE FROM creator_channels WHERE name=?", (name,))
            else:
                db.execute("INSERT INTO creator_channels(name,cid,title) VALUES(?,?,?) "
                           "ON CONFLICT(name) DO UPDATE SET cid=excluded.cid,title=excluded.title",
                           (name, channel["cid"], channel["title"]))

    def register(self, name, password, *, trial=True):
        """Grant a single free week on signup. trial=False models legacy pending accounts."""
        name = _name(name)
        if not isinstance(password, str) or not 10 <= len(password) <= 128 or not password.strip():
            raise ValueError("비밀번호는 10~128자로 입력해 주세요.")
        salt = secrets.token_bytes(16)
        digest = _digest(password, salt, _ROUNDS)
        with self._db(True) as db:
            now = int(time.time())
            expires = _grant_expiry(now, "week") if trial else 0
            try:
                db.execute("INSERT INTO members(name,salt,digest,rounds,created,state,expires,plan) "
                           "VALUES(?,?,?,?,?,?,?,?)",
                           (name, salt, digest, _ROUNDS, now, "approved" if trial else "pending",
                            expires, "week" if trial else ""))
            except sqlite3.IntegrityError as exc:
                raise ValueError("이미 사용 중인 아이디입니다.") from exc
            if trial:
                _record_trial(db, name, now, expires, "new")
        return name

    def login(self, name, password):
        name = _name(name)
        error = "아이디 또는 비밀번호를 확인해 주세요."
        if not isinstance(password, str) or len(password) > 128:
            raise ValueError(error)
        # Reserve an attempt before doing CPU work, including for unknown usernames.
        with self._db(True) as db:
            now = int(time.time())
            db.execute("DELETE FROM attempts WHERE created<=?", (now - 600,))
            if db.execute("SELECT count(*) FROM attempts WHERE name=?", (name,)).fetchone()[0] >= 5:
                raise ValueError("로그인 시도가 많습니다. 10분 후 다시 시도해 주세요.")
            attempt = db.execute("INSERT INTO attempts(name,created) VALUES(?,?)", (name, now)).lastrowid
            row = db.execute("SELECT salt,digest,rounds FROM members WHERE name=?", (name,)).fetchone()
        check = _digest(password, row["salt"] if row else bytes(16), row["rounds"] if row else _ROUNDS)
        if row is None or not hmac.compare_digest(check, row["digest"]):
            raise ValueError(error)
        with self._db(True) as db:
            db.execute("DELETE FROM attempts WHERE name=? AND id<=?", (name, attempt))
        return name

    def status(self, name):
        with self._db() as db:
            return _member(db, _name(name))

    def member_status(self, name):
        """Only for an authenticated member viewing their own account."""
        name = _name(name)
        # Ordinary workspace loads can read a consistent snapshot while another
        # connection writes. Only a first visit after migration may need a grant.
        with self._db() as db:
            due = db.execute("SELECT 1 FROM members WHERE name=? AND trial_due=1 AND "
                             + _NEVER_GRANTED, (name,)).fetchone()
            if not due:
                return _member_with_trial(db, name)
        # Release the read transaction before acquiring the write lock. Recheck
        # eligibility in the UPDATE in case another visit or grant won the race.
        with self._db(True) as db:
            now = int(time.time())
            expires = _grant_expiry(now, "week")
            issued = db.execute("UPDATE members SET plan='week',expires=?,trial_due=0 "
                                "WHERE name=? AND trial_due=1 AND " + _NEVER_GRANTED,
                                (expires, name)).rowcount
            if issued:
                _record_trial(db, name, now, expires, "catchup")
            return _member_with_trial(db, name)

    def users(self, *, preview=False):
        with self._db() as db:
            now = int(time.time())
            rows = db.execute("SELECT name,state,expires,plan FROM members ORDER BY created DESC,rowid DESC")
            users = [_status(row, now) for row in rows]
            if preview:
                for user in users:
                    if user["state"] != "suspended" and user["plan"] != "lifetime":
                        start = max(now, user["expires"])
                        user["estimates"] = {plan: _grant_expiry(start, plan) for plan in _PLANS}
            return users

    def grant(self, name, plan, expected_state, expected_expires, *, days=None):
        """Approve and issue one pass against the member version the admin saw."""
        if not isinstance(name, str):
            raise ValueError("회원 아이디를 확인해 주세요.")
        name = _name(name)
        if plan == "custom":
            if type(days) is not int or not 1 <= days <= 3650:
                raise ValueError("연장 일수는 1일부터 3,650일까지 정수로 입력해 주세요.")
        elif not isinstance(plan, str) or plan not in _PLANS or days is not None:
            raise ValueError("올바른 이용권을 선택해 주세요.")
        if (expected_state not in _STATES or type(expected_expires) is not int
                or expected_expires < 0):
            raise ValueError("회원 상태와 이용 기간을 다시 확인해 주세요.")
        with self._db(True) as db:
            user = _member(db, name)
            if user["state"] != expected_state or user["expires"] != expected_expires:
                raise ValueError("회원 상태나 만료일이 바뀌었습니다. 새로고침 후 다시 확인해 주세요.")
            if user["state"] == "suspended":
                raise ValueError("이용 정지를 해제한 후 지급해 주세요.")
            if user["plan"] == "lifetime":
                raise ValueError("이미 평생 무료 이용권을 보유한 회원입니다.")
            if plan == "lifetime" and db.execute(
                    "SELECT 1 FROM payments WHERE name=? AND state='pending'", (name,)).fetchone():
                raise ValueError("승인 대기 중인 가상 결제 신청을 먼저 처리해 주세요.")
            now = int(time.time())
            start = max(now, user["expires"])
            if plan == "custom":
                expires = start + days * 86400
                plan = f"days:{days}"
            else:
                expires = _grant_expiry(start, plan)
            db.execute("UPDATE members SET state='approved',plan=?,expires=? WHERE name=?",
                       (plan, expires, name))
            db.execute("INSERT INTO pass_grants(name,plan,created,previous_state,previous_plan,"
                       "previous_expires,expires) VALUES(?,?,?,?,?,?,?)",
                       (name, plan, now, user["state"], user["plan"], user["expires"], expires))
            return expires

    def set_state(self, name, state):
        name = _name(name)
        if state not in _STATES:
            raise ValueError("올바른 회원 상태를 선택해 주세요.")
        with self._db(True) as db:
            if not db.execute("UPDATE members SET state=? WHERE name=?", (state, name)).rowcount:
                raise ValueError("회원 정보를 찾을 수 없습니다.")

    def request_payment(self, name):
        name = _name(name)
        with self._db(True) as db:
            user = _member(db, name)
            if user["state"] != "approved":
                raise ValueError("가입 승인 후 이용권을 신청할 수 있습니다.")
            if user["plan"] == "lifetime":
                raise ValueError("평생 무료 이용권은 추가 결제가 필요하지 않습니다.")
            try:
                return db.execute("INSERT INTO payments(name,amount,created) VALUES(?,?,?)",
                                  (name, PRICE, int(time.time()))).lastrowid
            except sqlite3.IntegrityError as exc:
                raise ValueError("이미 승인 대기 중인 이용권 신청이 있습니다.") from exc

    def payments(self):
        with self._db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM payments ORDER BY id DESC")]

    def payment_for(self, name):
        with self._db() as db:
            row = db.execute("SELECT * FROM payments WHERE name=? ORDER BY id DESC LIMIT 1",
                             (_name(name),)).fetchone()
            return dict(row) if row else None

    def confirm(self, payment_id):
        return self._resolve(payment_id, True)

    def reject(self, payment_id):
        return self._resolve(payment_id, False)

    def _resolve(self, payment_id, confirm):
        # Lock before the read so concurrent approvals cannot add an extra month.
        with self._db(True) as db:
            row = db.execute("SELECT name FROM payments WHERE id=? AND state='pending'",
                             (payment_id,)).fetchone()
            if not row:
                raise ValueError("이미 처리했거나 존재하지 않는 이용권 신청입니다.")
            now, expires = int(time.time()), 0
            if confirm:
                user = _member(db, row["name"])
                if user["state"] != "approved":
                    raise ValueError("가입 승인된 회원만 이용권을 활성화할 수 있습니다.")
                if user["plan"] == "lifetime":
                    raise ValueError("평생 무료 이용권은 추가 결제가 필요하지 않습니다.")
                expires = _next_month(max(now, user["expires"]))
                db.execute("UPDATE members SET expires=?,plan='month' WHERE name=?", (expires, user["name"]))
            db.execute("UPDATE payments SET state=?,resolved=?,expires=? WHERE id=?",
                       ("confirmed" if confirm else "rejected", now, expires, payment_id))
            return expires

    def favorites(self, name):
        name = _name(name)
        with self._db() as db:
            if not _member(db, name)["active"]:
                raise ValueError("이용권이 활성화된 회원만 즐겨찾기를 볼 수 있습니다.")
            rows = db.execute("SELECT data FROM favorites WHERE name=? ORDER BY rowid DESC", (name,))
            return [json.loads(row["data"]) for row in rows]

    def toggle_favorite(self, name, video):
        name = _name(name)
        vid = str(video.get("video_id", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            raise ValueError("동영상 ID를 확인해 주세요.")
        with self._db(True) as db:
            if not _member(db, name)["active"]:
                raise ValueError("이용권이 활성화된 회원만 즐겨찾기를 변경할 수 있습니다.")
            if db.execute("DELETE FROM favorites WHERE name=? AND video_id=?", (name, vid)).rowcount:
                return False
            data = {"video_id": vid}
            for key in ("title", "channel_title", "timestamp", "keyword"):
                data[key] = str(video.get(key, ""))[:500]
            for key in ("view_count", "like_count", "comment_count"):
                try:
                    data[key] = max(0, int(video.get(key, 0)))
                except (ValueError, TypeError, OverflowError):
                    data[key] = 0
            db.execute("INSERT INTO favorites(name,video_id,data) VALUES(?,?,?)",
                       (name, vid, json.dumps(data, ensure_ascii=False)))
            return True
