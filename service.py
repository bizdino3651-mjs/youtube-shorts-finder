"""Server-side session and access control for the Shortpa test service."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections import OrderedDict

import creator_channel


def _text(v, limit=128):
    if not isinstance(v, str) or len(v) > limit:
        raise ValueError("입력한 내용을 확인해 주세요.")
    return v


ADMIN_MIN_LENGTH = 12
# Public repository: keep the owner's login name out of the UI and source.
# This identifies the account only. The password stays in server secrets.
OWNER_ID_DIGEST = "7d520139061a63e4e85e26506b80e7712a438253f6cff9565b3db626d8c5a898"
LOGIN_ERROR = "아이디 또는 비밀번호를 확인해 주세요."
PASS_LABELS = {"week": "7일", "month": "1개월", "year": "1년", "lifetime": "평생 무료"}
SEARCH_TTL = 28 * 86400
RECENT_LIMIT = 300
GUEST_OPS = ("login", "register", "owner", "refresh", "logout")


def _admin_key(secret):
    if not isinstance(secret, str) or not ADMIN_MIN_LENGTH <= len(secret.strip()) <= 256:
        return None
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _is_owner_id(normalized):
    return hmac.compare_digest(hashlib.sha256(normalized.encode()).hexdigest(), OWNER_ID_DIGEST)


class TabTickets:
    """Single-use, in-process member login recovery. Never cache an owner or a model."""
    IDLE = 30 * 60
    LIMIT = 10000

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = OrderedDict()

    def revoke(self, session):
        with self.lock:
            self.entries.pop(session.pop("ticket_id", None), None)

    def issue(self, session):
        self.revoke(session)
        now = int(time.time())
        if not session.get("name") or session.get("owner") or session.get("until", 0) <= now:
            return None
        token = secrets.token_urlsafe(32)
        key = hashlib.sha256(token.encode()).digest()
        with self.lock:
            while self.entries and (len(self.entries) >= self.LIMIT or
                                    next(iter(self.entries.values()))[2] <= now):
                self.entries.popitem(last=False)
            self.entries[key] = (session["name"], session["until"], now + self.IDLE)
            session["ticket_id"] = key
        return token

    def touch(self, session):
        key = session.get("ticket_id")
        if not key:
            return
        now = int(time.time())
        with self.lock:
            entry = self.entries.get(key)
            if not entry:
                return
            name, until, expires = entry
            if min(until, expires) <= now or name != session.get("name"):
                self.entries.pop(key)
                return
            self.entries[key] = (name, until, now + self.IDLE)
            self.entries.move_to_end(key)

    def recover(self, token):
        if not isinstance(token, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
            return None
        with self.lock:
            entry = self.entries.pop(hashlib.sha256(token.encode()).digest(), None)
        if entry and min(entry[1:]) > time.time():
            return entry[:2]
        return None


class Service:
    def __init__(self, store, session, owner_secret, api_enabled, search, search_store=None, video_lookup=None,
                 *, observer=None):
        self.db = store
        self.s = session
        self.api = bool(api_enabled)
        self.search = search
        self.search_store = search_store
        self.video_lookup = video_lookup
        self.observer = observer
        self.owner = _admin_key(owner_secret)
        self.s.setdefault("nonce", secrets.token_hex(16))

    def admin(self):
        return bool(self.owner and self.s.get("owner_until", 0) > time.time()
                    and hmac.compare_digest(self.s.get("owner", b""), self.owner))

    def member(self):
        if self.s.get("name") and self.s.get("until", 0) > time.time():
            try:
                return self.db.member_status(self.s["name"])
            except ValueError:
                pass
        return None

    def _clear_search(self):
        for key in ("results", "query", "search_meta"):
            self.s.pop(key, None)

    def _live(self, now):
        stamp = self.s.get("search_meta", {}).get("stamp") or self.s.get("search_at", 0)
        if stamp <= now - SEARCH_TTL:
            self._clear_search()
        return self.s.get("results", [])

    def _recent(self):
        if self.search_store is None:
            return []
        try:
            recent = self.search_store.recent(limit=RECENT_LIMIT)
        except (sqlite3.Error, OSError):
            return []
        # Only share public video fields, never the search term that found a video.
        return [[*r[:8], "", *r[9:]] for r in recent[:RECENT_LIMIT]
                if isinstance(r, (list, tuple)) and len(r) == 15]

    def _extend_catalog(self, data):
        seen = {r[0] for r in data["rows"]}
        extra = []
        for row in self._recent():
            if row[0] not in seen:
                extra.append(row)
                seen.add(row[0])
        if extra:
            data["rows"] = [*data["rows"], *extra]
            data["count"] = len(data["rows"])
        try:
            stats = self.search_store.stats()
        except (sqlite3.Error, OSError):
            return
        data["search_stats"] = {k: stats[k] for k in ("videos", "popular", "remaining")
                                if type(stats.get(k)) is int}

    def reset(self):
        self._clear_search()
        for key in ("name", "until", "owner", "owner_until", "search_at", "local_term_at",
                    "url_result", "url_at", "channel_at"):
            self.s.pop(key, None)

    def model(self, rows, preview, stamp):
        member = self.member()
        owner = self.admin()
        if not owner and member is None:
            self.s.pop("url_result", None)
            # The introduction page needs only the authentication controls. Do
            # not serialize a preview or replay private feedback after timeout.
            self._clear_search()
            feedback = self.s.get("feedback")
            if feedback and feedback.get("op") not in GUEST_OPS:
                feedback = None
            return dict(nonce=self.s["nonce"], active=False, admin=False, user=None,
                        configured=bool(self.owner), admin_min=ADMIN_MIN_LENGTH,
                        rows=[], count=0, latest="", saved=[], marks={"k": [], "c": []},
                        feedback=feedback, server_time=int(time.time()))
        active = bool(owner or member and member["active"])
        data = dict(nonce=self.s["nonce"], active=active, admin=owner, configured=bool(self.owner),
                    user=member, api=self.api, rows=rows if active else preview, count=len(rows),
                    latest=stamp, feedback=self.s.get("feedback"), saved=[], marks={"k": [], "c": []},
                    admin_min=ADMIN_MIN_LENGTH, server_time=int(time.time()))
        if owner:
            data.update(users=self.db.users(preview=True), payments=self.db.payments())
        if member:
            data["payment"] = self.db.payment_for(member["name"])
        if active:
            name = member["name"] if member else "@owner"
            if self.observer is not None:
                data["watch24"] = self.observer.list_for(name, data["server_time"])
            report = self.s.get("url_result")
            if report and report["actor"] == name and data["server_time"] - report["stamp"] < 21600:
                data["url_result"] = report["data"]
            else:
                self.s.pop("url_result", None)
            with self.db._db() as db:
                for r in db.execute("SELECT kind,val FROM marks WHERE name=? ORDER BY rowid DESC", (name,)):
                    data["marks"][r["kind"]].append(r["val"])
                selection = db.execute("SELECT cid,title FROM creator_channels WHERE name=?", (name,)).fetchone()
                data["creator_channel"] = dict(selection) if selection else None
                data["watch_ids"] = dict(db.execute("SELECT channel,cid FROM watch_ids WHERE name=?", (name,)))
                data["news_read"] = [r[0] for r in db.execute(
                    "SELECT token FROM news_reads WHERE name=? AND stamp>=?", (name, data["server_time"]-8*86400))]
            if member:
                data["saved"] = self.db.favorites(name)
            else:
                with self.db._db() as db:
                    db.execute("CREATE TABLE IF NOT EXISTS owner_videos (vid TEXT PRIMARY KEY, obj TEXT)")
                    data["saved"] = [json.loads(r[0]) for r in db.execute("SELECT obj FROM owner_videos ORDER BY rowid DESC")]
            if self.search_store is not None:
                self._extend_catalog(data)
            data["live"] = self._live(data["server_time"])
            data["query"] = self.s.get("query", "")
            data["search_meta"] = self.s.get("search_meta", {})
        else:
            self.s.pop("url_result", None)
            self._clear_search()
        return data

    def handle(self, event, rows, *, channel_map=None):
        if not isinstance(event, dict) or event.get("nonce") != self.s["nonce"]:
            return False
        nonce = self.s["nonce"]
        self.s["nonce"] = secrets.token_hex(16)
        op = event.get("op", "")
        if not isinstance(op, str) or len(op) > 24:
            op = ""
        try:
            msg = self.execute(op, event, rows, channel_map=channel_map)
            ok = True
        except ValueError as e:
            ok, msg = False, str(e)
        except Exception:
            ok, msg = False, "요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."
        self.s["feedback"] = dict(id=nonce, ok=ok, message=msg, op=op)
        return True

    def _search(self, name, e, now, *, local):
        if not local and self.search_store is not None:
            self._clear_search()
        query = _text(e.get("query"), 80).strip()
        if self.search_store is None and (local or not self.api):
            raise ValueError("YouTube 검색 키가 연결되지 않았습니다. 수집 자료를 검색해 주세요.")
        if not query:
            raise ValueError("검색어를 입력해 주세요.")
        throttle, seconds = ("local_term_at", 2) if local else ("search_at", 5)
        if throttle in self.s and self.s[throttle] + seconds > now:
            raise ValueError(f"{seconds}초 뒤 다시 검색해 주세요.")
        order, days = e.get("order", "relevance"), e.get("days", 7)
        region, longform = e.get("region", "KR"), e.get("longform") is True
        if (order not in ("relevance", "date", "viewCount") or type(days) is not int
                or not 0 <= days <= 3650 or not re.fullmatch("[A-Z]{2}", _text(region, 2))):
            raise ValueError("검색 조건을 확인해 주세요.")
        self.s[throttle] = now
        if self.search_store is None:
            self._clear_search()
            found = self.search(query, order, days, longform, region)
            self.s.update(results=found, query=query)
            return f"YouTube에서 영상 {len(found)}개를 찾았습니다."

        fetch = self.search if self.api and not local else None
        try:
            result = self.search_store.request(name, query, order, days, longform, region, fetch)
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise ValueError("검색 요청을 처리할 수 없습니다. 잠시 후 다시 시도해 주세요.") from exc
        if local:
            return "수집 영상에서 검색했습니다."
        source, stamp = result["source"], result["stamp"]
        if source in ("youtube", "cache", "stale") and stamp <= now - SEARCH_TTL:
            source, stamp = "catalog", 0
        found = [] if source in ("catalog", "limited") else result["rows"]
        messages = {
            "youtube": f"YouTube에서 영상 {len(found)}개를 찾았습니다.",
            "cache": f"최근 검색 결과에서 영상 {len(found)}개를 찾았습니다.",
            "stale": f"실시간 조회가 어려워 이전 검색 결과 {len(found)}개를 표시합니다.",
            "catalog": "실시간 결과가 없어 수집 영상에서 검색합니다.",
            "limited": "실시간 검색 한도에 도달해 수집 영상에서 검색합니다.",
        }
        message = messages[source]
        self.s.update(results=found, query=query, search_meta={"source": source, "stamp": stamp})
        return message

    def _authenticate(self, op, e, now):
        self._clear_search()
        name = unicodedata.normalize("NFC", _text(e.get("name", "")).strip()).lower()
        reserved = _is_owner_id(name)
        if op == "register" and reserved:
            raise ValueError("이미 사용 중인 아이디입니다.")
        if op == "owner" and not reserved:
            raise ValueError(LOGIN_ERROR)
        if reserved:
            if not self.owner:
                raise ValueError(LOGIN_ERROR)
            if self.s.get("blocked", 0) > now:
                raise ValueError("잠시 후 다시 시도해 주세요.")
            password = _text(e.get("password"), 256)
            # Share the attempt limit between sessions. Member IDs cannot contain @.
            with self.db._db(True) as db:
                db.execute("DELETE FROM attempts WHERE name='@owner' AND created<=?", (now - 60,))
                if db.execute("SELECT count(*) FROM attempts WHERE name='@owner'").fetchone()[0] >= 5:
                    raise ValueError("로그인 시도가 많습니다. 1분 후 다시 시도해 주세요.")
                valid = hmac.compare_digest(hashlib.sha256(password.encode()).digest(), self.owner)
                if valid:
                    db.execute("DELETE FROM attempts WHERE name='@owner'")
                else:
                    db.execute("INSERT INTO attempts(name,created) VALUES('@owner',?)", (now,))
                    legacy = op == "login" and db.execute(
                        "SELECT 1 FROM members WHERE name=?", (name,)
                    ).fetchone()
            if valid:
                self.reset()
                self.s.update(owner=self.owner, owner_until=now + 3600)
                return "관리자로 로그인했습니다."
            self.s["blocked"] = now + 4
            if not legacy:
                raise ValueError(LOGIN_ERROR)
            # A pre-existing namesake may still sign in as an ordinary member
            # on the main form. Its credentials can never grant owner access.
        if op == "register":
            if self.s.get("joined", 0) + 30 > now:
                raise ValueError("잠시 후 다시 가입해 주세요.")
            user = self.db.register(name, _text(e.get("password")))
            self.s["joined"] = now
        else:
            user = self.db.login(name, _text(e.get("password")))
        self.reset()
        self.s.update(name=user, until=now + 8 * 3600)
        return "가입이 완료됐습니다. 지금부터 7일간 무료로 이용할 수 있습니다." if op == "register" else "로그인했습니다."

    def execute(self, op, e, rows, *, channel_map=None):
        now = int(time.time())
        user = None
        if op not in GUEST_OPS and not self.admin():
            user = self.member()
            if user is None:
                self._clear_search()
                raise ValueError("로그인 후 이용해 주세요.")
        if op == "logout":
            self.reset()
            return "로그아웃했습니다."
        if op == "refresh":
            return "최신 상태를 확인했습니다."
        if op in ("login", "register", "owner"):
            return self._authenticate(op, e, now)
        if op in ("state", "confirm", "reject", "grant"):
            if not self.admin():
                raise ValueError("관리자 로그인이 필요합니다.")
            if op == "grant":
                name = _text(e.get("name"), 24)
                plan = _text(e.get("plan"), 12)
                state = _text(e.get("expected_state"), 12)
                expires = e.get("expected_expires")
                if plan == "custom":
                    days = e.get("days")
                    self.db.grant(name, plan, state, expires, days=days)
                    return f"{name}님의 이용 기간을 {days}일 연장했습니다."
                if plan not in PASS_LABELS or "days" in e or type(expires) is not int or expires < 0:
                    raise ValueError("이용권과 회원의 현재 상태를 확인해 주세요.")
                self.db.grant(name, plan, state, expires)
                return f"{name}님에게 {PASS_LABELS[plan]} 이용권을 지급했습니다."
            if op == "state":
                self.db.set_state(_text(e.get("name")), _text(e.get("state")))
                return "회원 상태를 변경했습니다."
            if type(e.get("pid")) is not int:
                raise ValueError("신청 번호를 확인해 주세요.")
            if op == "confirm":
                self.db.confirm(e["pid"])
                return "가상 결제를 승인했습니다. 한 달 이용권이 적용됐습니다."
            self.db.reject(e["pid"])
            return "이용권 신청을 반려했습니다."
        if op == "pay" and user:
            self.db.request_payment(user["name"])
            return "가상 결제를 신청했습니다. 실제 청구는 없습니다."
        if not (self.admin() or user and user["active"]):
            self._clear_search()
            raise ValueError("사용 가능한 이용권이 필요합니다.")
        name = user["name"] if user else "@owner"
        if op == "channel_clear":
            self.db.set_creator_channel(name, None)
            return "내 채널 등록을 해제했어요."
        if op == "channel_bind":
            token = creator_channel.parse(_text(e.get("channel"), 512))
            channel = creator_channel.known(token, (rows, self._live(now), self._recent()), channel_map or {})
            if not channel:
                if not self.api or self.video_lookup is None:
                    raise ValueError("현재는 숏파에 수집된 채널 ID 또는 해당 채널의 /channel/ 주소만 등록할 수 있어요.")
                if now - self.s.get("channel_at", 0) < 5:
                    raise ValueError("5초 뒤 다시 시도해 주세요.")
                self.s["channel_at"] = now
                channel = self.video_lookup.channel(token)
            self.db.set_creator_channel(name, channel)
            return "분석할 공개 채널을 등록했어요."
        if op in ("watch24_start", "watch24_stop"):
            vid = _text(e.get("vid"), 11)
            if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid) or self.observer is None:
                raise ValueError("추적할 공개 쇼츠를 확인해 주세요.")
            if op == "watch24_stop":
                self.observer.stop(name, vid)
                return "24시간 추적 목록에서 삭제했습니다."
            report = self.s.get("url_result")
            if (not self.api or not report or report["actor"] != name or
                    now - report["stamp"] >= 21600 or report["data"]["row"][0] != vid or
                    report["data"]["fmt"][1] != "short"):
                raise ValueError("주소로 공개 쇼츠를 다시 분석해 주세요.")
            self.observer.start(name, vid, report["data"]["row"][14], now)
            return "24시간 추적을 시작했습니다. 쇼츠 타이밍에서 확인할 수 있습니다."
        if op == "analyze_url":
            vid = _text(e.get("vid"), 11)
            if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
                raise ValueError("유튜브 쇼츠 주소를 확인해 주세요.")
            if not self.api or self.video_lookup is None:
                raise ValueError("현재 수집된 쇼츠만 분석할 수 있습니다. YouTube 조회 키를 확인해 주세요.")
            if now - self.s.get("url_at", 0) < 5:
                raise ValueError("5초 뒤 다시 분석해 주세요.")
            self.s["url_at"] = now
            result = self.video_lookup.read(vid)
            # The shared lookup can be evicted while a viewer is still on the
            # report. Preserve the viewer's recent observations across cache changes.
            previous = self.s.get("url_result")
            if previous and previous["actor"] == name and now - previous["stamp"] < 21600:
                prior = previous["data"]
                if prior["row"][0] == vid and prior["row"][14] == result["row"][14]:
                    from datetime import datetime, timedelta
                    from shortdata import compact_timeline
                    last = result["row"][5]
                    cutoff = (datetime.fromisoformat(last) - timedelta(hours=6)).isoformat(" ")
                    points = {s: v for s, v in prior["timeline"] if cutoff <= s < last}
                    points.update(result["timeline"])
                    result = dict(result, timeline=compact_timeline(sorted(points.items()), preserve_latest_pair=True))
            self.s["url_result"] = dict(actor=name, stamp=now, data=result)
            return "쇼츠 분석을 열었습니다."
        if op in ("search", "local_term"):
            return self._search(name, e, now, local=op == "local_term")
        if op == "read_news":
            tokens = e.get("tokens")
            if not isinstance(tokens, list) or not 1 <= len(tokens) <= 500 or any(
                    not isinstance(t, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}:(?:new|m(?:10|50|100)|[krf]?[0-9]{8})", t)
                    for t in tokens):
                raise ValueError("알림 목록을 다시 확인해 주세요.")
            with self.db._db(True) as db:
                db.execute("DELETE FROM news_reads WHERE stamp<?", (now-8*86400,))
                db.executemany("INSERT OR REPLACE INTO news_reads VALUES(?,?,?)",
                               [(name, token, now) for token in set(tokens)])
            return "알림을 읽음으로 표시했습니다."
        if op == "mark":
            kind, val = e.get("kind"), _text(e.get("val"), 200).strip()
            if not val or kind not in ("k", "c"):
                raise ValueError("저장할 항목을 확인해 주세요.")
            cid = ""
            if kind == "c" and e.get("vid"):
                vid = _text(e["vid"], 11)
                cid = next((r[14] for source in (rows, self._live(now), self._recent())
                            for r in source if r[0] == vid and r[2] == val and r[14]), "")
            with self.db._db(True) as db:
                if db.execute("DELETE FROM marks WHERE name=? AND kind=? AND val=?", (name, kind, val)).rowcount:
                    if kind == "c":
                        db.execute("DELETE FROM watch_ids WHERE name=? AND channel=?", (name, val))
                    return "즐겨찾기에서 해제했습니다."
                db.execute("INSERT INTO marks VALUES(?,?,?)", (name, kind, val))
                if cid:
                    db.execute("INSERT OR REPLACE INTO watch_ids VALUES(?,?,?)", (name, val, cid))
            return "즐겨찾기에 저장했습니다."
        if op == "favorite":
            vid = _text(e.get("vid"), 11)
            row = next((r for source in (self._live(now), rows)
                        for r in source if r[0] == vid), None)
            if row is None:
                row = next((r for r in self._recent() if r[0] == vid), None)
            video = dict(video_id=vid)
            if row:
                video.update(title=row[1],channel_title=row[2],view_count=row[3],timestamp=row[5],
                             keyword=row[8],like_count=row[11],comment_count=row[12])
            if self.admin():
                with self.db._db(True) as db:
                    db.execute("CREATE TABLE IF NOT EXISTS owner_videos (vid TEXT PRIMARY KEY, obj TEXT)")
                    added = not db.execute("DELETE FROM owner_videos WHERE vid=?", (vid,)).rowcount
                    if added and not row:
                        raise ValueError("영상을 찾을 수 없습니다.")
                    if added:
                        db.execute("INSERT INTO owner_videos VALUES(?,?)", (vid, json.dumps(video)))
            else:
                if not row and not any(x["video_id"] == vid for x in self.db.favorites(name)):
                    raise ValueError("영상을 찾을 수 없습니다.")
                added = self.db.toggle_favorite(name, video)
            return "영상이 저장됐습니다." if added else "영상 저장을 해제했습니다."
        raise ValueError("지원하지 않는 요청입니다.")
