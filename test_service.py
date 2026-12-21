"""Run with python -m unittest test_service. No live services."""
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from membership import Store
from service import Service


STAMP = "2026-12-15 19:11:00"


def row(vid, title):
    return [vid, title, "채널", 400, 31, STAMP, STAMP, 100, "검색어", None, "", 30, 12, "KR", "c1"]


PREVIEW = [row("public12345", "미리보기")]
PRIVATE = row("secret12345", "비공개")
LIVE = row("result12345", "실시간")
ROWS = PREVIEW + [PRIVATE]


class ServiceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Store(Path(temp.name) / "membership.sqlite")
        self.key, self.password = (secrets.token_urlsafe(24) for _ in range(2))
        self.name = "member01"
        self.search = Mock(return_value=[LIVE])
        self.public = self.new()
        self.member = self.new()
        self.admin = self.new()
        self.event(self.admin, "owner", password=self.key)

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
        self.assertEqual(data["rows"], PREVIEW)
        self.assertEqual(data["saved"], [])
        self.assertEqual(data["marks"], {"k": [], "c": []})
        for key in ("users", "payments", "live", "query"):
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

    def test_approval_pending_payment_and_rejection(self):
        pid = self.order()
        self.assert_limited(self.member)
        self.assert_no_moderation(self.member)
        self.event(self.member, "pay", False)
        self.assertEqual(self.model(self.admin)["payments"][0]["amount"], 19900)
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
        self.event(a, "owner", False, password="wrong")
        self.event(a, "owner", False, password=self.key)

    def test_owner_boundary_and_session_limit(self):
        key = secrets.token_hex(6)
        def login_form(secret):
            return Service(self.db, {}, secret, False, self.search)
        self.assertFalse(self.model(login_form(key[:-1]))["configured"])
        self.assertFalse(self.model(login_form(" "*12))["configured"])
        owner = login_form(key)
        self.assertFalse(owner.admin())
        self.event(owner, "owner", password=key)
        self.assertTrue(owner.admin())
        self.assertNotIn(key, repr(self.model(owner)))
        with patch("time.time", return_value=1000):
            for _ in range(5):
                self.event(login_form(key), "owner", False, password="incorrect")
            self.event(login_form(key), "owner", False, password=key)
        with patch("time.time", return_value=1061):
            self.event(login_form(key), "owner", password=key)

    def test_disabled_search(self):
        self.activate()
        self.member.api = False
        self.event(self.member, "search", False, query="동물")
        self.search.assert_not_called()


if __name__ == "__main__":
    unittest.main()
