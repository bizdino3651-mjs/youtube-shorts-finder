"""Server-side session and access control for the Shortpa test service."""
import hashlib
import hmac
import json
import re
import secrets
import time


def _text(v, limit=128):
    if not isinstance(v, str) or len(v) > limit:
        raise ValueError("입력한 내용을 확인해 주세요.")
    return v


ADMIN_MIN_LENGTH = 12
PASS_LABELS = {"week": "7일", "month": "1개월", "year": "1년", "lifetime": "평생 무료"}


def _admin_key(secret):
    if not isinstance(secret, str) or not ADMIN_MIN_LENGTH <= len(secret.strip()) <= 256:
        return None
    return hashlib.sha256(secret.encode("utf-8")).digest()


class Service:
    def __init__(self, store, session, owner_secret, api_enabled, search):
        self.db = store
        self.s = session
        self.api = bool(api_enabled)
        self.search = search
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

    def reset(self):
        for key in ("name", "until", "owner", "owner_until", "results", "query", "search_at"):
            self.s.pop(key, None)

    def model(self, rows, preview, stamp):
        member = self.member()
        owner = self.admin()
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
            with self.db._db() as db:
                db.execute("CREATE TABLE IF NOT EXISTS marks (name TEXT, kind TEXT, val TEXT, PRIMARY KEY(name,kind,val))")
                for r in db.execute("SELECT kind,val FROM marks WHERE name=? ORDER BY rowid DESC", (name,)):
                    data["marks"][r["kind"]].append(r["val"])
            if member:
                data["saved"] = self.db.favorites(name)
            else:
                with self.db._db() as db:
                    db.execute("CREATE TABLE IF NOT EXISTS owner_videos (vid TEXT PRIMARY KEY, obj TEXT)")
                    data["saved"] = [json.loads(r[0]) for r in db.execute("SELECT obj FROM owner_videos ORDER BY rowid DESC")]
            data["live"] = self.s.get("results", [])
            data["query"] = self.s.get("query", "")
        else:
            self.s.pop("results", None)
            self.s.pop("query", None)
        return data

    def handle(self, event, rows):
        if not isinstance(event, dict) or event.get("nonce") != self.s["nonce"]:
            return False
        nonce = self.s["nonce"]
        self.s["nonce"] = secrets.token_hex(16)
        op = event.get("op", "")
        if not isinstance(op, str) or len(op) > 24:
            op = ""
        try:
            msg = self.execute(op, event, rows)
            ok = True
        except ValueError as e:
            ok, msg = False, str(e)
        except Exception:
            ok, msg = False, "요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."
        self.s["feedback"] = dict(id=nonce, ok=ok, message=msg, op=op)
        return True

    def execute(self, op, e, rows):
        now = int(time.time())
        if op == "logout":
            self.reset()
            return "로그아웃했습니다."
        if op == "refresh":
            return "최신 상태를 확인했습니다."
        if op == "owner":
            if not self.owner:
                raise ValueError("서버에서 관리자 비밀번호를 설정해 주세요.")
            if self.s.get("blocked", 0) > now:
                raise ValueError("잠시 후 다시 시도해 주세요.")
            password = _text(e.get("password"), 256)
            # Share the attempt limit between sessions. Member IDs cannot contain @.
            with self.db._db(True) as db:
                db.execute("DELETE FROM attempts WHERE name='@owner' AND created<=?", (now - 60,))
                if db.execute("SELECT count(*) FROM attempts WHERE name='@owner'").fetchone()[0] >= 5:
                    raise ValueError("관리자 로그인 시도가 많습니다. 1분 후 다시 시도해 주세요.")
                valid = hmac.compare_digest(hashlib.sha256(password.encode()).digest(), self.owner)
                if valid:
                    db.execute("DELETE FROM attempts WHERE name='@owner'")
                else:
                    db.execute("INSERT INTO attempts(name,created) VALUES('@owner',?)", (now,))
            if not valid:
                self.s["blocked"] = now + 4
                raise ValueError("관리자 비밀번호를 확인해 주세요.")
            self.reset()
            self.s.update(owner=self.owner, owner_until=now + 3600)
            return "관리자로 로그인했습니다."
        if op in ("login", "register"):
            if op == "register":
                if self.s.get("joined", 0) + 30 > now:
                    raise ValueError("잠시 후 다시 가입해 주세요.")
                user = self.db.register(_text(e.get("name")), _text(e.get("password")))
                self.s["joined"] = now
            else:
                user = self.db.login(_text(e.get("name")), _text(e.get("password")))
            self.reset()
            self.s.update(name=user, until=now + 8 * 3600)
            return "가입이 완료됐습니다. 지금부터 7일간 무료로 이용할 수 있습니다." if op == "register" else "로그인했습니다."
        if op in ("state", "confirm", "reject", "grant"):
            if not self.admin():
                raise ValueError("관리자 로그인이 필요합니다.")
            if op == "grant":
                name = _text(e.get("name"), 24)
                plan = _text(e.get("plan"), 12)
                state = _text(e.get("expected_state"), 12)
                expires = e.get("expected_expires")
                if plan not in PASS_LABELS or type(expires) is not int or expires < 0:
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
        user = self.member()
        if op == "pay" and user:
            self.db.request_payment(user["name"])
            return "가상 결제를 신청했습니다. 실제 청구는 없습니다."
        if not (self.admin() or user and user["active"]):
            raise ValueError("사용 가능한 이용권이 필요합니다.")
        name = user["name"] if user else "@owner"
        if op == "search":
            query = _text(e.get("query"), 80).strip()
            if not self.api:
                raise ValueError("YouTube 검색 키가 연결되지 않았습니다. 수집 자료를 검색해 주세요.")
            if not query:
                raise ValueError("검색어를 입력해 주세요.")
            if self.s.get("search_at", 0) + 5 > now:
                raise ValueError("5초 뒤 다시 검색해 주세요.")
            self.s["search_at"] = now
            self.s["results"] = []
            self.s["query"] = ""
            order = e.get("order", "relevance")
            days = e.get("days", 7)
            region = e.get("region", "KR")
            if (order not in ("relevance", "date", "viewCount") or type(days) is not int
                    or not 0 <= days <= 3650 or not re.fullmatch("[A-Z]{2}", _text(region, 2))):
                raise ValueError("검색 조건을 확인해 주세요.")
            found = self.search(query, order, days, e.get("longform") is True, region)
            self.s.update(results=found, query=query)
            return f"YouTube에서 영상 {len(found)}개를 찾았습니다."
        if op == "mark":
            kind, val = e.get("kind"), _text(e.get("val"), 200).strip()
            if not val or kind not in ("k", "c"):
                raise ValueError("저장할 항목을 확인해 주세요.")
            with self.db._db(True) as db:
                if db.execute("DELETE FROM marks WHERE name=? AND kind=? AND val=?", (name, kind, val)).rowcount:
                    return "즐겨찾기에서 해제했습니다."
                db.execute("INSERT INTO marks VALUES(?,?,?)", (name, kind, val))
            return "즐겨찾기에 저장했습니다."
        if op == "favorite":
            vid = _text(e.get("vid"), 11)
            row = next((r for source in (self.s.get("results", []), rows)
                        for r in source if r[0] == vid), None)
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
