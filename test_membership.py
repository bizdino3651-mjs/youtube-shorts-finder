import secrets
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from membership import KST, Store


def when(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=KST).timestamp())


class MembershipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "private" / "members.db"
        self.db = Store(self.path)
        self.pw = secrets.token_urlsafe(24)
        self.a = self.db.register("  테스터_ABC  ", self.pw)

    def activate(self, name):
        self.db.set_state(name, "approved")
        return self.db.confirm(self.db.request_payment(name))

    def test_accounts(self):
        self.assertEqual(self.a, "테스터_abc")
        self.assertEqual(self.db.login("테스터_Abc", self.pw), self.a)
        self.assertEqual(self.db.users(), [
            dict(name=self.a, state="pending", expires=0, active=False)])
        for name in (self.a, "관리자", "ADMIN", "ab", "o'brien", "a" * 25, ""):
            with self.assertRaises(ValueError):
                self.db.register(name, self.pw)
        for password in ("short", "a" * 129, " " * 10):
            with self.assertRaises(ValueError):
                self.db.register("shorts", password)
        self.db.register("other", self.pw)
        con = sqlite3.connect(self.path)
        try:
            rows = con.execute("SELECT salt,digest FROM members").fetchall()
        finally:
            con.close()
        self.assertNotEqual(rows[0][0], rows[1][0])
        self.assertNotEqual(rows[0][1], rows[1][1])
        self.assertNotIn(self.pw.encode(), self.path.read_bytes())

    def test_limiter_survives_new_connections(self):
        with patch("membership.time.time", return_value=1000):
            for _ in range(5):
                with self.assertRaisesRegex(ValueError, "비밀번호"):
                    self.db.login(self.a, self.pw + "x")
            with self.assertRaisesRegex(ValueError, "10분"):
                Store(self.path).login(self.a.upper(), self.pw)
        with patch("membership.time.time", return_value=1600):
            self.assertEqual(self.db.login(self.a, self.pw), self.a)

    def test_pending_suspended_rejected(self):
        self.assertIsNone(self.db.payment_for(self.a))
        with self.assertRaises(ValueError):
            self.db.request_payment(self.a)
        self.db.set_state(self.a, "approved")
        self.assertFalse(self.db.status(self.a)["active"])
        order = self.db.request_payment(self.a)
        self.assertEqual(self.db.payment_for(self.a)["amount"], 19900)
        with self.assertRaises(ValueError):
            self.db.request_payment(self.a)
        self.db.set_state(self.a, "suspended")
        with self.assertRaises(ValueError):
            self.db.confirm(order)
        self.db.reject(order)
        with self.assertRaises(ValueError):
            self.db.confirm(order)
        expiry = self.activate(self.a)
        self.assertEqual(self.db.payment_for(self.a)["expires"], expiry)
        self.assertEqual([p["state"] for p in self.db.payments()], ["confirmed", "rejected"])
        self.assertTrue(self.db.status(self.a)["active"])
        self.db.set_state(self.a, "suspended")
        self.assertFalse(self.db.status(self.a)["active"])

    def test_calendar_in_korea(self):
        with patch("membership.time.time", return_value=when("2027-01-31 00:01:12")):
            feb = self.activate(self.a)
            self.assertEqual(feb, when("2027-02-28 00:01:12"))
            march = self.activate(self.a)
            self.assertEqual(march, when("2027-03-28 00:01:12"))
        with patch("membership.time.time", return_value=march):
            self.assertFalse(self.db.status(self.a)["active"])
        with patch("membership.time.time", return_value=when("2027-12-31 23:15")):
            self.assertEqual(self.activate(self.a), when("2028-01-31 23:15"))
            self.assertEqual(self.activate(self.a), when("2028-02-29 23:15"))

    def test_concurrent_requests_and_confirmations(self):
        self.db.set_state(self.a, "approved")

        def race(action, arg):
            def run(_):
                try:
                    return action(arg)
                except ValueError:
                    return None
            with ThreadPoolExecutor(max_workers=6) as pool:
                successes = [out for out in pool.map(run, range(6)) if out is not None]
            self.assertEqual(len(successes), 1)
            return successes[0]

        order = race(self.db.request_payment, self.a)
        expires = race(self.db.confirm, order)
        self.assertEqual(self.db.status(self.a)["expires"], expires)
        self.assertEqual(len(self.db.payments()), 1)
        with self.assertRaises(ValueError):
            self.db.reject(order)

    def test_favorites(self):
        video = dict(video_id="abcdefgh_-1", title="테스트", view_count=123)
        with self.assertRaises(ValueError):
            self.db.toggle_favorite(self.a, video)
        expiry = self.activate(self.a)
        b = self.db.register("another", self.pw)
        self.activate(b)
        self.assertTrue(self.db.toggle_favorite(self.a, video))
        self.assertEqual(Store(self.path).favorites(self.a)[0]["title"], "테스트")
        self.assertEqual(self.db.favorites(b), [])
        with self.assertRaises(ValueError):
            self.db.toggle_favorite(self.a, {"video_id": "bad!"})
        self.assertFalse(self.db.toggle_favorite(self.a, video))
        self.assertEqual(self.db.favorites(self.a), [])
        with patch("membership.time.time", return_value=expiry):
            with self.assertRaises(ValueError):
                self.db.favorites(self.a)


if __name__ == "__main__":
    unittest.main()
