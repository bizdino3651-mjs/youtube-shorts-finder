"""Run with python -m unittest test_service. No live services."""
import hashlib
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from membership import Store
from search_store import SearchStore
from service import Service


STAMP = "2026-12-15 19:11:00"


def row(vid, title):
    return [vid, title, "채널", 400, 31, STAMP, STAMP, 100, "검색어", None, "", 30, 12, "KR", "c1"]


PREVIEW = [row("public12345", "미리보기")]
PRIVATE = row("secret12345", "비공개")
LIVE = row("result12345", "실시간")
ROWS = PREVIEW + [PRIVATE]


class ServiceTest(unittest.TestCase):
    def test_watch24_requires_recent_own_short_analysis(self):
        from unittest.mock import ANY
        observer = self.admin.observer = self.public.observer = Mock()
        observer.list_for.return_value = []
        target = row("t0000000000", "테스트")
        target[14] = "UC" + "Y" * 22
        vid = target[0]
        self.event(self.public, "watch24_start", False, vid=vid)
        self.event(self.public, "watch24_stop", False, vid=vid)
        self.assertNotIn("watch24", self.model(self.public))
        self.event(self.admin, "watch24_start", False, vid=vid)
        self.admin.video_lookup = Mock()
        self.admin.video_lookup.read.return_value = dict(row=target, fmt=[31, "short"],
                                                        timeline=[[STAMP, 400]], peers=[])
        self.event(self.admin, "analyze_url", vid=vid)
        self.event(self.admin, "watch24_start", False, vid="t0000000001")
        self.event(self.admin, "watch24_start", vid=vid)
        self.assertEqual(self.model(self.admin)["watch24"], [])
        observer.list_for.assert_called_with("@owner", ANY)
        self.admin.s["url_result"]["stamp"] -= 21601
        self.event(self.admin, "watch24_start", False, vid=vid)
        observer.start.assert_called_once_with("@owner", vid, target[14], ANY)
        self.event(self.admin, "watch24_stop", vid=vid)
        observer.stop.assert_called_once_with("@owner", vid)

    def test_public_url_lookup_is_gated_throttled_and_session_local(self):
        from report_data import apply_report
        lookup = Mock()
        target = row("t0000000000", "공개 쇼츠")
        peer = row("p0000000000", "비교")
        result = dict(row=target, fmt=[31, "short"], timeline=[[STAMP, 400]],
                      peers=[[peer, [31, "short"]]])
        lookup.read.return_value = result
        self.admin.video_lookup = self.public.video_lookup = lookup
        self.event(self.public, "analyze_url", False, vid=target[0])
        self.event(self.admin, "analyze_url", False, vid="not a url")
        lookup.read.assert_not_called()
        self.event(self.admin, "analyze_url", vid=target[0])
        self.event(self.admin, "analyze_url", False, vid=target[0])
        lookup.read.assert_called_once_with(target[0])
        data = self.model(self.admin)
        apply_report(data)
        self.assertEqual(data["analyzed_id"], target[0])
        self.assertEqual(data["peer_ids"], [peer[0]])
        self.assertEqual(len(ROWS), 2)
        self.assertEqual(data["count"], 4)
        self.assertEqual(data["video_formats"][target[0]], [31, "short"])
        self.assertNotIn("url_result", self.model(self.public))
        # Preserve the earlier archive point without changing the cached API result.
        old = list(target)
        old[5:8] = ["2026-12-13 01:02:03", "2026-12-12 00:00:00", 80]
        second = dict(active=True, rows=[old], url_result=result)
        apply_report(second)
        self.assertEqual(second["rows"][0][7], 80)
        self.assertEqual(len(second["timeline"][target[0]]), 3)
        self.assertEqual(target[7], 100)
        self.event(self.admin, "logout")
        self.assertNotIn("url_result", self.admin.s)

    def test_recent_url_observations_survive_cache_eviction_and_archive_sampling(self):
        from report_data import apply_report
        lookup = self.admin.video_lookup = Mock()
        vid = 't0000000000'
        def visit(stamp, count):
            target = row(vid, '테스트')
            target[3], target[5], target[6], target[7] = count, stamp, stamp, count
            lookup.read.return_value = dict(row=target, fmt=[31, "short"],
                                            timeline=[[stamp, count]], peers=[])
            self.admin.s.pop('url_at', None)
            self.event(self.admin, 'analyze_url', vid=vid)
        visit('2026-12-30 12:09:00', 1000)
        visit('2026-12-30 12:20:00', 1100)
        visit('2026-12-30 12:33:00', 1100)
        data = self.model(self.admin)
        data['timeline'] = {vid: [[f'2026-12-{d:02} 01:00:00', d] for d in range(1, 31)]}
        apply_report(data)
        self.assertEqual(len(data['timeline'][vid]), 30)
        self.assertEqual([b for _, b in data['timeline'][vid][-3:]], [1000, 1100, 1100])
        self.assertIn(['2026-12-23 01:00:00', 23], data['timeline'][vid])
        self.assertEqual(len(lookup.read.return_value['timeline']), 1)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Store(Path(temp.name) / "membership.sqlite")
        self.key, self.password = (secrets.token_urlsafe(24) for _ in range(2))
        self.owner_name = "test_owner_01"
        configured_id = patch("service.OWNER_ID_DIGEST", hashlib.sha256(self.owner_name.encode()).hexdigest())
        configured_id.start()
        self.addCleanup(configured_id.stop)
        self.name = "member01"
        self.search = Mock(return_value=[LIVE])
        self.public = self.new()
        self.member = self.new()
        self.admin = self.new()
        self.event(self.admin, "owner", name=self.owner_name, password=self.key)

    def new(self):
        return Service(self.db, {}, self.key, True, self.search)

    def model(self, service):
        return service.model(ROWS, PREVIEW, STAMP)

    def event(self, service, op, ok=True, **kwargs):
        event = dict(nonce=service.s["nonce"], op=op, **kwargs)
        self.assertTrue(service.handle(event, ROWS))
        msg = service.s["feedback"]
        self.assertEqual(msg["ok"], ok, msg["message"])
        self.assertEqual(msg["id"], event["nonce"])
        self.assertNotEqual(service.s["nonce"], event["nonce"])
        return event

    def assert_limited(self, service):
        data = self.model(service)
        self.assertFalse(data["active"])
        self.assertFalse(data["admin"])
        if data["user"] is None:
            self.assertEqual(data["rows"], [])
            self.assertEqual((data["count"], data["latest"]), (0, ""))
            self.assertNotIn("api", data)
            self.assertNotIn("payment", data)
            self.assertNotIn(PREVIEW[0][0], repr(data))
        else:
            self.assertEqual(data["rows"], PREVIEW)
            self.assertEqual((data["count"], data["latest"]), (len(ROWS), STAMP))
        self.assertEqual(data["saved"], [])
        self.assertEqual(data["marks"], {"k": [], "c": []})
        for key in ("users", "payments", "live", "query", "search_meta", "search_stats"):
            self.assertNotIn(key, data)
        for hidden in (self.key, self.password, PRIVATE[0], LIVE[0]):
            self.assertNotIn(hidden, repr(data))
        self.event(service, "search", False, query="new")
        self.event(service, "favorite", False, vid=PRIVATE[0])
        self.event(service, "mark", False, kind="k", val="cat")

    def assert_no_moderation(self, service):
        self.event(service, "grant", False, name=self.name, plan="lifetime",
                   expected_state="pending", expected_expires=0)
        self.event(service, "state", False, name=self.name, state="approved")
        self.event(service, "confirm", False, pid=1)
        self.event(service, "reject", False, pid=1)
        self.assertNotIn("payments", self.model(service))
        self.assertNotIn("users", self.model(service))

    def register(self):
        # Simulate a pre-trial account awaiting approval.
        self.db.register(self.name, self.password, trial=False)
        self.event(self.member, "login", name=self.name, password=self.password)

    def test_signup_is_immediate_and_plan_is_server_controlled(self):
        start = self.model(self.member)["server_time"]
        self.event(self.member, "register", name=self.name, password=self.password,
                   plan="lifetime", trial=False)
        data = self.model(self.member)
        self.assertIn("7일", data["feedback"]["message"])
        self.assertTrue(data["active"])
        self.assertEqual(data["rows"], ROWS)
        self.assertEqual(data["user"]["plan"], "week")
        end = data["user"]["expires"]
        self.assertEqual(data["user"]["trial_start"], end - 604800)
        self.assertEqual(data["user"]["trial_end"], end)
        self.assertLessEqual(start + 604800, end)
        self.assertLessEqual(end, data["server_time"] + 604800)
        self.assertEqual(self.db.payments(), [])
        self.assert_no_moderation(self.member)
        self.assertNotIn("estimates", data["user"])
        estimates = self.model(self.admin)["users"][0]["estimates"]
        self.assertEqual(estimates["week"], end + 604800)
        self.assertEqual(estimates["lifetime"], 0)
        self.event(self.member, "logout")
        self.event(self.member, "login", name=self.name, password=self.password)
        self.assertEqual(self.model(self.member)["user"]["expires"], end)
        self.assertEqual(self.model(self.member)["user"]["trial_start"], end - 604800)
        self.assertNotIn("trial_start", self.model(self.public))
        self.assertNotIn("trial_end", self.model(self.public))
        with patch("time.time", return_value=end):
            self.event(self.member, "login", name=self.name, password=self.password)
            self.assert_limited(self.member)
            self.assertEqual(self.model(self.member)["user"]["expires"], end)
            self.assertEqual(self.model(self.member)["user"]["trial_end"], end)

    def test_trial_dates_survive_extension_and_do_not_transfer_to_another_account(self):
        self.event(self.member, "register", name=self.name, password=self.password)
        trial = self.model(self.member)["user"]
        self.event(self.admin, "grant", name=self.name, plan="month",
                   expected_state="approved", expected_expires=trial["expires"])
        current = self.model(self.member)["user"]
        self.assertEqual(current["trial_start"], trial["trial_start"])
        self.assertEqual(current["trial_end"], trial["expires"])
        self.assertGreater(current["expires"], current["trial_end"])
        self.event(self.member, "logout")
        self.assertIsNone(self.model(self.member)["user"])
        name = self.db.register("existing01", self.password, trial=False)
        self.event(self.admin, "grant", name=name, plan="week",
                   expected_state="pending", expected_expires=0)
        self.event(self.member, "login", name=name, password=self.password)
        another = self.model(self.member)["user"]
        self.assertTrue(another["active"])
        self.assertNotIn("trial_start", another)
        self.assertNotIn("trial_end", another)

    def order(self):
        self.register()
        self.event(self.admin, "state", name=self.name, state="approved")
        self.event(self.member, "pay")
        return self.model(self.member)["payment"]["id"]

    def activate(self):
        self.event(self.admin, "confirm", pid=self.order())
        self.assertTrue(self.model(self.member)["active"])

    def test_guest_can_only_authenticate_and_cannot_read_shared_data(self):
        guest, store = self.shared()
        guest.s.update(results=[LIVE], query="비공개", search_meta={"stamp": int(time.time())},
                       feedback={"op": "grant", "message": "비공개"})
        state = self.model(guest)
        self.assertNotIn("비공개", repr(state))
        self.assertEqual(set(state), {"nonce", "user", "admin", "active", "configured",
                                      "admin_min", "server_time", "feedback", "rows",
                                      "latest", "count", "saved", "marks"})
        self.assert_limited(guest)
        for op in ("local_term", "pay", "confirm", "reject", "grant", "state",
                   "unknown", "search", "favorite", "mark"):
            self.event(guest, op, False, query="숨김", name="@owner", vid=LIVE[0], admin=True)
            self.assertEqual(guest.s["feedback"]["message"], "로그인 후 이용해 주세요.")
        self.event(guest, "refresh")
        self.assertEqual(self.model(guest)["feedback"]["op"], "refresh")
        self.event(guest, "logout")
        self.event(guest, "login", False, name=self.name, password=self.password)
        self.assertFalse(self.model(guest)["feedback"]["ok"])
        self.assertFalse(store.mock_calls)
        self.search.assert_not_called()

    def test_expired_admin_feedback_is_not_sent_to_the_guest(self):
        self.register()
        self.event(self.admin, "grant", name=self.name, plan="week",
                   expected_state="pending", expected_expires=0)
        self.assertIn(self.name, self.model(self.admin)["feedback"]["message"])
        with patch("time.time", return_value=self.admin.s["owner_until"]):
            guest = self.model(self.admin)
            self.assertIsNone(guest["feedback"])
            self.assertNotIn(self.name, repr(guest))
            self.assertEqual(guest["rows"], [])

    def test_public_and_pending_cannot_see_member_data(self):
        self.assert_limited(self.public)
        self.assert_no_moderation(self.public)
        self.event(self.public, "pay", False)
        self.register()
        self.assert_limited(self.member)
        self.assert_no_moderation(self.member)
        self.event(self.member, "pay", False)
        self.search.assert_not_called()
        self.assertEqual(self.db.status(self.name)["state"], "pending")
        self.assertEqual(self.db.payments(), [])

    def test_saved_channel_and_read_alerts_belong_to_member(self):
        self.order()
        ticket = self.model(self.member)["payment"]["id"]
        self.event(self.admin, "confirm", pid=ticket)
        self.event(self.member, "mark", kind="c", val=PRIVATE[2], vid=PRIVATE[0])
        self.assertEqual(self.model(self.member)["watch_ids"], {PRIVATE[2]: PRIVATE[14]})
        tokens = [PRIVATE[0]+":"+t for t in ("new", "20261228", "m10", "m50", "m100", "k20261228", "r20261228", "f20261228")]
        self.event(self.member, "read_news", False, tokens=[PRIVATE[0]+":m11"])
        self.event(self.member, "read_news", tokens=tokens)
        self.event(self.member, "read_news", tokens=tokens)
        self.assertCountEqual(self.model(self.member)["news_read"], tokens)
        self.assertEqual(self.model(self.admin)["news_read"], [])
        self.assertNotIn("news_read", self.model(self.public))
        self.event(self.public, "read_news", False, tokens=tokens)
        self.event(self.member, "read_news", False, tokens=["invalid"])
        self.event(self.member, "mark", kind="c", val=PRIVATE[2])
        self.assertEqual(self.model(self.member)["watch_ids"], {})

    def test_approval_pending_payment_and_rejection(self):
        pid = self.order()
        self.assert_limited(self.member)
        self.assert_no_moderation(self.member)
        self.event(self.member, "pay", False)
        self.assertEqual(self.model(self.admin)["payments"][0]["amount"], 9900)
        self.assertEqual(self.model(self.member)["payment"]["amount"], 9900)
        self.event(self.admin, "confirm", False, pid=True)
        self.event(self.admin, "reject", pid=pid)
        self.assert_limited(self.member)
        self.assertEqual(self.model(self.member)["payment"]["state"], "rejected")
        self.event(self.member, "pay")
        pid2 = self.model(self.member)["payment"]["id"]
        self.assertNotEqual(pid, pid2)
        self.event(self.admin, "confirm", pid=pid2)
        self.assertTrue(self.model(self.member)["active"])
        self.assert_no_moderation(self.member)
        self.search.assert_not_called()

    def test_pass_approval_for_pending_member_is_atomic(self):
        self.register()
        self.assert_limited(self.member)
        self.assertEqual(self.db.status(self.name)["state"], "pending")
        details = dict(name=self.name, expected_state="pending", expected_expires=0)
        for bad in ("", "free", None, 1, []):
            self.event(self.admin, "grant", False, plan=bad, **details)
        self.event(self.admin, "grant", False, plan="week", **{**details, "expected_expires": False})
        self.assertEqual(self.db.status(self.name)["state"], "pending")
        issued = self.event(self.admin, "grant", plan="week", **details)
        self.assertFalse(self.admin.handle(issued, ROWS))
        self.event(self.admin, "grant", False, plan="year", **details)
        self.assertTrue(self.model(self.member)["active"])
        current = self.model(self.member)["user"]
        self.assertEqual((current["state"], current["plan"]), ("approved", "week"))
        self.event(self.admin, "grant", plan="lifetime", name=self.name,
                   expected_state="approved", expected_expires=current["expires"])
        self.assertEqual(self.model(self.member)["user"]["plan"], "lifetime")
        self.assertTrue(self.model(self.member)["active"])
        self.event(self.member, "pay", False)
        self.assertEqual(self.db.payments(), [])
        self.event(self.admin, "state", name=self.name, state="suspended")
        self.assert_limited(self.member)
        self.event(self.admin, "state", name=self.name, state="approved")
        self.assertTrue(self.model(self.member)["active"])

    def test_custom_extension_is_admin_only_and_scoped_to_one_account(self):
        self.event(self.member, "register", name=self.name, password=self.password)
        self.db.register("another_member", self.password)
        other = self.db.member_status("another_member")
        before = self.model(self.member)["user"]
        details = dict(name=self.name, expected_state="approved", expected_expires=before["expires"])
        for actor in (self.public, self.member):
            self.event(actor, "grant", False, plan="custom", days=14, **details)
        self.event(self.admin, "grant", False, plan="custom", **details)
        for days in (True, "14", 1.0, -1, 0, 3651):
            self.event(self.admin, "grant", False, plan="custom", days=days, **details)
        self.event(self.admin, "grant", False, plan="week", days=14, **details)
        self.event(self.admin, "grant", False, plan="days:14", **details)
        self.assertEqual(self.model(self.member)["user"], before)
        issued = self.event(self.admin, "grant", plan="custom", days=14, **details)
        self.assertIn("14일", self.admin.s["feedback"]["message"])
        self.assertFalse(self.admin.handle(issued, ROWS))
        self.event(self.admin, "grant", False, plan="custom", days=14, **details)
        after = self.model(self.member)["user"]
        self.assertEqual(after["expires"], before["expires"] + 14 * 86400)
        self.assertEqual(after["trial_end"], before["trial_end"])
        self.assertEqual(self.db.member_status("another_member"), other)
        self.assertEqual(self.db.payments(), [])
        target = next(u for u in self.model(self.admin)["users"] if u["name"] == self.name)
        self.assertEqual(set(target["estimates"]), {"week", "month", "year", "lifetime"})
        self.assertEqual(target["estimates"]["week"], after["expires"] + 7 * 86400)

    def test_nonce_replay_ignored(self):
        member = self.member
        nonce = member.s["nonce"]
        for bad in [None, [], "owner", {}, dict(nonce="other", op="logout")]:
            self.assertFalse(member.handle(bad, ROWS))
        self.assertEqual(nonce, member.s["nonce"])
        stale = self.event(member, "register", name=self.name, password=self.password)
        self.assertFalse(member.handle(stale, ROWS))
        self.assertFalse(self.admin.handle(stale, ROWS))
        self.event(self.admin, "state", name=self.name, state="approved")
        pay = self.event(member, "pay")
        self.assertFalse(member.handle(pay, ROWS))
        confirmation = self.event(self.admin, "confirm", pid=1)
        exp = self.db.status(self.name)["expires"]
        self.assertFalse(self.admin.handle(confirmation, ROWS))
        self.event(self.admin, "confirm", False, pid=1)
        self.assertEqual(self.db.status(self.name)["expires"], exp)
        self.assertEqual(len(self.db.payments()), 1)
        self.model(member)
        add = self.event(member, "favorite", vid=PRIVATE[0])
        self.assertFalse(member.handle(add, ROWS))
        self.assertEqual(len(self.db.favorites(self.name)), 1)

    def test_login_search_favorites_and_logout(self):
        self.activate()
        m = self.member
        self.event(m, "logout")
        self.assert_limited(m)
        self.event(m, "login", False, name=self.name, password="incorrect")
        self.assert_limited(m)
        self.event(m, "login", name=self.name.upper(), password=self.password)
        self.assertEqual(self.model(m)["rows"], ROWS)
        self.event(m, "search", query="  강아지  ")
        self.search.assert_called_once_with("강아지", "relevance", 7, False, "KR")
        self.assertEqual(self.model(m)["live"], [LIVE])
        self.event(m, "search", False, query="too soon")
        self.event(m, "favorite", vid=PRIVATE[0])
        self.event(m, "favorite", vid=LIVE[0])
        self.event(m, "favorite", False, vid="unknown_vid")
        self.event(m, "mark", kind="k", val="동물")
        self.event(m, "mark", kind="c", val="채널")
        self.assertEqual(self.model(m)["marks"], {"k":["동물"], "c":["채널"]})
        self.assertEqual([v["video_id"] for v in self.model(m)["saved"]], [LIVE[0], PRIVATE[0]])
        self.assertEqual(self.model(m)["saved"][0]["like_count"], 30)
        self.event(m, "logout")
        self.assert_limited(m)
        self.assertNotIn("results", m.s)
        self.assertNotIn("name", m.s)
        self.event(m, "login", name=self.name, password=self.password)
        self.assertEqual(len(self.model(m)["saved"]), 2)
        self.assertEqual(self.model(m)["live"], [])
        self.event(m, "favorite", vid=LIVE[0])
        self.event(m, "mark", kind="k", val="동물")
        self.assertEqual(len(self.model(m)["saved"]), 1)
        self.assertEqual(self.model(m)["marks"]["k"], [])

    def test_expired_and_suspended_member_loses_data(self):
        self.activate()
        m = self.member
        self.event(m, "search", query="동물")
        self.event(m, "favorite", vid=PRIVATE[0])
        self.event(self.admin, "state", name=self.name, state="suspended")
        self.assert_limited(m)
        self.event(m, "pay", False)
        self.event(self.admin, "state", name=self.name, state="approved")
        self.assertEqual(self.model(m)["live"], [])
        exp = self.db.status(self.name)["expires"]
        with patch("time.time", return_value=exp):
            self.assertIsNone(m.member())
            self.event(m, "login", name=self.name, password=self.password)
            self.assertIsNotNone(m.member())
            self.assert_limited(m)
            self.event(m, "pay")
            self.assertEqual(self.model(m)["payment"]["state"], "pending")

    def test_owner_signs_in_from_main_form_without_a_trial(self):
        session = self.public
        self.assertNotIn(self.owner_name, repr(self.model(session)))
        with patch("time.time", return_value=2000):
            self.event(session, "login", name="  " + self.owner_name.upper() + " ", password=self.key)
            data = self.model(session)
            self.assertTrue(data["admin"] and data["active"])
            self.assertIsNone(data["user"])
            self.assertEqual(data["users"], [])
            self.assertEqual(session.s["owner_until"], 5600)
            self.assertNotIn(self.key, repr(data))
            self.event(session, "logout")
            self.assert_limited(session)

    def test_both_login_forms_require_matching_owner_id_and_password(self):
        for op in ("login", "owner"):
            for name, password in (("", self.key), (self.name, self.key), (self.owner_name, self.password)):
                session = self.new()
                self.event(session, op, False, name=name, password=password)
                self.assertFalse(session.admin())
                self.assert_no_moderation(session)
        self.event(self.public, "owner", False, password=self.key)
        self.assert_limited(self.public)
        for name in (self.owner_name, " " + self.owner_name.upper() + " "):
            self.event(self.member, "register", False, name=name, password=self.password)
        self.assertEqual(self.db.users(), [])

    def test_existing_member_with_owner_name_gets_no_admin_rights(self):
        self.db.register(self.owner_name, self.password)
        self.event(self.member, "login", name=self.owner_name, password=self.password)
        self.assertEqual(self.member.member()["name"], self.owner_name)
        self.assertFalse(self.member.admin())
        self.assert_no_moderation(self.member)
        self.event(self.public, "login", name=self.owner_name, password=self.key)
        self.assertTrue(self.public.admin())
        self.assertIsNone(self.public.member())

    def test_admin_timeout_rotation_and_logout(self):
        a = self.admin
        with patch("time.time", return_value=a.s["owner_until"]):
            self.assert_limited(a)
            self.assert_no_moderation(a)
        for secret in ("", "short", secrets.token_urlsafe(24)):
            alt = Service(self.db, a.s.copy(), secret, True, self.search)
            self.assert_limited(alt)
            self.assert_no_moderation(alt)
        self.event(a, "logout")
        self.assert_limited(a)
        self.assert_no_moderation(a)
        self.assertNotIn("owner", a.s)
        self.event(a, "owner", False, name=self.owner_name, password="wrong")
        self.event(a, "login", False, name=self.owner_name, password=self.key)

    def test_owner_boundary_and_session_limit(self):
        key = secrets.token_hex(6)
        def login_form(secret):
            return Service(self.db, {}, secret, False, self.search)
        self.assertFalse(self.model(login_form(key[:-1]))["configured"])
        self.assertFalse(self.model(login_form(" "*12))["configured"])
        owner = login_form(key)
        self.assertFalse(owner.admin())
        self.event(owner, "owner", name=self.owner_name, password=key)
        self.assertTrue(owner.admin())
        self.assertNotIn(key, repr(self.model(owner)))
        with patch("time.time", return_value=1000):
            for op in ("login", "owner", "login", "login", "owner"):
                self.event(login_form(key), op, False, name=self.owner_name, password="incorrect")
            for op in ("login", "owner"):
                self.event(login_form(key), op, False, name=self.owner_name, password=key)
        with patch("time.time", return_value=1061):
            self.event(login_form(key), "owner", name=self.owner_name, password=key)

    def test_disabled_search(self):
        self.activate()
        self.member.api = False
        self.event(self.member, "search", False, query="동물")
        self.search.assert_not_called()

    def shared(self, *, api=True):
        store = Mock(spec=["request", "recent", "stats"])
        store.stats.return_value = dict(videos=8, popular=2, remaining=5, user="hidden_user",
                                        query="private_query")
        store.recent.return_value = []
        store.request.return_value = dict(rows=[LIVE], source="youtube", stamp=int(time.time()))
        service = Service(self.db, {}, self.key, api, self.search, search_store=store)
        return service, store

    def test_members_share_one_fetch_and_one_automatic_refresh(self):
        store = SearchStore(self.db)
        now = int(time.time())
        with patch("time.time", return_value=now):
            for i, query in enumerate(["오로라   TV", "오로라 tv", "오로라 TV"]):
                member = Service(self.db, {}, self.key, True, self.search, search_store=store)
                self.event(member, "register", name="testmember"+str(i), password=self.password)
                before = self.model(member)
                if i:
                    self.assertEqual(before["rows"][-1][0], LIVE[0])
                    self.assertNotIn("오로라", repr(before))
                self.event(member, "search", query=query, order="viewCount", days=0, region="KR")
                after = self.model(member)
                self.assertEqual(after["search_meta"]["source"], "cache" if i else "youtube")
                self.assertEqual(after["live"][0][8], query)
                self.assertEqual(after["rows"][-1][8], "")
                self.assertEqual(after["count"], len(ROWS)+1)
            self.assertEqual(self.search.call_count, 1)
            self.assertEqual(store.stats(), dict(videos=1, popular=1, remaining=35))
            self.assertIsNone(store.refresh_one(self.search))
        with patch("time.time", return_value=now+86401):
            self.assertEqual(store.refresh_one(self.search)["source"], "youtube")
            self.assertEqual(self.search.call_count, 2)
            self.assertIsNone(store.refresh_one(self.search))
            self.assertEqual(store.stats()["videos"], 1)

    def test_shared_search_access_and_account_transitions(self):
        member, store = self.shared()
        self.assert_limited(member)
        self.event(member, "local_term", False, query="공개")
        self.db.register(self.name, self.password, trial=False)
        self.event(member, "login", name=self.name, password=self.password)
        self.assert_limited(member)
        self.event(member, "local_term", False, query="대기")
        self.assertFalse(store.mock_calls)
        self.event(self.admin, "grant", name=self.name, plan="week",
                   expected_state="pending", expected_expires=0)
        event = self.event(member, "search", query="  고양이  ", name="@owner",
                           order="date", days=30, longform=True, region="JP")
        self.assertFalse(member.handle(event, ROWS))
        store.request.assert_called_once_with(self.name, "고양이", "date", 30, True, "JP", self.search)
        data = self.model(member)
        self.assertEqual(data["query"], "고양이")
        self.assertEqual(data["live"], [LIVE])
        self.assertEqual(data["search_meta"], {"source": "youtube", "stamp": store.request.return_value["stamp"]})
        self.assertEqual(data["search_stats"], dict(videos=8, popular=2, remaining=5))
        self.assertNotIn("private_query", repr(data))
        self.assertNotIn("hidden_user", repr(data))
        self.event(member, "favorite", vid=LIVE[0])
        self.assertEqual(self.db.favorites(self.name)[0]["video_id"], LIVE[0])
        self.event(self.admin, "state", name=self.name, state="suspended")
        store.reset_mock()
        self.assert_limited(member)
        self.assertFalse(store.mock_calls)
        self.event(self.admin, "state", name=self.name, state="approved")
        self.assertEqual(self.model(member)["search_meta"], {})
        self.assertEqual(self.model(member)["live"], [])
        self.event(member, "owner", name=self.owner_name, password=self.key)
        self.event(member, "search", query="쇼츠")
        store.request.assert_called_once_with("@owner", "쇼츠", "relevance", 7, False, "KR", self.search)
        self.event(member, "login", name=self.name, password=self.password)
        self.assertEqual(self.model(member)["query"], "")
        self.assertEqual(self.model(member)["search_meta"], {})
        self.event(member, "search", query="여행")
        self.event(member, "logout")
        self.assert_limited(member)
        self.assertFalse({"query", "results", "search_meta", "search_at", "local_term_at"} & member.s.keys())

    def test_recent_video_merge_privacy_and_favorites(self):
        member, store = self.shared()
        self.event(member, "register", name=self.name, password=self.password)
        fresh = row("recent12345", "새 영상")
        fresh[8] = "다른 회원의 검색어"
        store.recent.return_value = [row(PRIVATE[0], "중복"), fresh, fresh]
        data = self.model(member)
        store.recent.assert_called_once_with(limit=300)
        self.assertEqual(data["rows"][:2], ROWS)
        self.assertEqual(len(ROWS), 2)
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["rows"][2][0], fresh[0])
        self.assertEqual(data["rows"][2][8], "")
        self.assertNotIn("다른 회원의 검색어", repr(data))
        self.assertEqual(fresh[8], "다른 회원의 검색어")
        self.event(member, "favorite", vid=fresh[0])
        self.assertEqual(self.db.favorites(self.name)[0]["keyword"], "")
        self.event(member, "owner", name=self.owner_name, password=self.key)
        self.event(member, "favorite", vid=fresh[0])
        self.assertEqual(self.model(member)["saved"][0]["video_id"], fresh[0])
        store.recent.return_value = []
        self.event(member, "favorite", vid=fresh[0])
        self.assertEqual(self.model(member)["saved"], [])

    def test_local_term_has_no_fetch_and_independent_cooldown(self):
        member, store = self.shared()
        self.event(member, "register", name=self.name, password=self.password)
        now = int(time.time())
        with patch("service.time.time", return_value=now):
            self.model(member)
            self.event(member, "refresh")
            self.event(member, "local_term", False, query=" ")
            self.event(member, "local_term", False, query="여행", days=True)
            store.request.assert_not_called()
            self.event(member, "local_term", query="  여행 ", region="US", order="viewCount", days=0)
            store.request.assert_called_once_with(self.name, "여행", "viewCount", 0, False, "US", None)
            self.assertEqual(self.model(member)["live"], [])
            self.assertEqual(self.model(member)["search_meta"], {})
            self.event(member, "local_term", False, query="연속")
            self.event(member, "search", query="쇼츠")
            self.event(member, "search", False, query="연속")
            self.assertEqual(self.model(member)["query"], "")
            self.assertEqual(self.model(member)["search_meta"], {})
            self.assertEqual(store.request.call_count, 2)
        with patch("service.time.time", return_value=now + 2):
            self.event(member, "local_term", query="영화")
            self.event(member, "search", False, query="연속")
        with patch("service.time.time", return_value=now + 5):
            self.event(member, "search", query="동물")
        self.search.assert_not_called()

    def test_cached_fallbacks_and_stale_search_expiry(self):
        member, store = self.shared(api=False)
        self.event(member, "register", name=self.name, password=self.password)
        now = int(time.time())
        for index, source in enumerate(("cache", "limited", "stale", "catalog")):
            when = now + index * 5
            has_rows = source in ("cache", "stale")
            stamp = when - 3600 if has_rows else 0
            store.request.return_value = dict(rows=[LIVE], stamp=stamp, source=source, username="not_public")
            with patch("service.time.time", return_value=when):
                self.event(member, "search", query=source)
                store.request.assert_called_with(self.name, source, "relevance", 7, False, "KR", None)
                model = self.model(member)
                self.assertEqual(model["live"], [LIVE] if has_rows else [])
                self.assertEqual(model["query"], source)
                self.assertEqual(model["search_meta"], {"source": source, "stamp": stamp})
        store.request.return_value = dict(rows=[LIVE], source="stale", stamp=now + 21 - 28 * 86400)
        with patch("service.time.time", return_value=now + 20):
            self.event(member, "search", query="만료 예정")
            self.assertEqual(self.model(member)["live"], [LIVE])
        with patch("service.time.time", return_value=now + 21):
            self.event(member, "favorite", False, vid=LIVE[0])
            self.assertEqual(self.model(member)["live"], [])
            self.assertEqual(self.model(member)["query"], "")
            self.assertEqual(self.model(member)["search_meta"], {})
        with patch("service.time.time", return_value=now + 25):
            self.event(member, "search", query="만료")
            self.assertEqual(self.model(member)["search_meta"], {"source": "catalog", "stamp": 0})
            self.assertEqual(self.model(member)["live"], [])
        self.search.assert_not_called()

    def test_failed_search_clears_previous_results(self):
        member, store = self.shared()
        self.event(member, "register", name=self.name, password=self.password)
        now = int(time.time())
        with patch("service.time.time", return_value=now):
            self.event(member, "search", query="예전 검색")
        with patch("service.time.time", return_value=now + 5):
            store.request.side_effect = ValueError("private_error")
            self.event(member, "search", False, query="새 검색")
            model = self.model(member)
            self.assertNotIn("private_error", repr(model))
            self.assertEqual(model["live"], [])
            self.assertEqual(model["query"], "")
            self.assertEqual(model["search_meta"], {})


if __name__ == "__main__":
    unittest.main()
