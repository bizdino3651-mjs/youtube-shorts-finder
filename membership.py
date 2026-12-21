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


PRICE = 19_900
KST = timezone(timedelta(hours=9))
_ROUNDS = 600_000
_STATES = ("pending", "approved", "suspended")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    name TEXT PRIMARY KEY, salt BLOB NOT NULL, digest BLOB NOT NULL, rounds INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','approved','suspended')),
    expires INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL
);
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
CREATE TABLE IF NOT EXISTS favorites (
    name TEXT NOT NULL REFERENCES members(name), video_id TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY(name,video_id)
);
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


def _status(row, now):
    if row is None:
        raise ValueError("회원 정보를 찾을 수 없습니다. 다시 로그인해 주세요.")
    return dict(name=row["name"], state=row["state"], expires=row["expires"],
                active=row["state"] == "approved" and row["expires"] > now)


def _member(db, name):
    row = db.execute("SELECT name,state,expires FROM members WHERE name=?", (name,)).fetchone()
    return _status(row, int(time.time()))


class Store:
    """File-backed SQLite store shared across app sessions on one host."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(_SCHEMA)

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

    def register(self, name, password):
        name = _name(name)
        if not isinstance(password, str) or not 10 <= len(password) <= 128 or not password.strip():
            raise ValueError("비밀번호는 10~128자로 입력해 주세요.")
        salt = secrets.token_bytes(16)
        digest = _digest(password, salt, _ROUNDS)
        with self._db(True) as db:
            try:
                db.execute("INSERT INTO members(name,salt,digest,rounds,created) VALUES(?,?,?,?,?)",
                           (name, salt, digest, _ROUNDS, int(time.time())))
            except sqlite3.IntegrityError as exc:
                raise ValueError("이미 사용 중인 아이디입니다.") from exc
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

    def users(self):
        with self._db() as db:
            now = int(time.time())
            rows = db.execute("SELECT name,state,expires FROM members ORDER BY created DESC,rowid DESC")
            return [_status(row, now) for row in rows]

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
            if _member(db, name)["state"] != "approved":
                raise ValueError("가입 승인 후 이용권을 신청할 수 있습니다.")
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
                expires = _next_month(max(now, user["expires"]))
                db.execute("UPDATE members SET expires=? WHERE name=?", (expires, user["name"]))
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
