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
        self.a = self.db.register("  테스터_ABC  ", self.pw, trial=False)

    def activate(self, name):
        self.db.set_state(name, "approved")
        return self.db.confirm(self.db.request_payment(name))

    def test_accounts(self):
        self.assertEqual(self.a, "테스터_abc")
        self.assertEqual(self.db.login("테스터_Abc", self.pw), self.a)
        self.assertEqual(self.db.users(), [
            dict(name=self.a, state="pending", expires=0, active=False, plan="")])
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
        self.assertEqual(self.db.payment_for(self.a)["amount"], 9900)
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

    def test_price_change_keeps_original_order_amount(self):
        self.db.set_state(self.a, "approved")
        with patch("membership.PRICE", 19_900):
            earlier = self.db.request_payment(self.a)
        self.assertEqual(self.db.payment_for(self.a)["amount"], 19_900)
        self.db.confirm(earlier)
        self.db.request_payment(self.a)
        self.assertEqual([(p["state"], p["amount"]) for p in self.db.payments()],
                         [("pending", 9_900), ("confirmed", 19_900)])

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

    def test_trial_once_at_signup(self):
        start = when("2028-02-24 23:59:59")
        end = when("2028-03-02 23:59:59")
        with patch("membership.time.time", return_value=start):
            name = self.db.register("First", self.pw)
            status = dict(name=name, state="approved", active=True, plan="week", expires=end)
            self.assertEqual(self.db.status(name), status)
            self.assertEqual(self.db.member_status(name), dict(status, trial_start=start, trial_end=end))
            self.assertIn(status, self.db.users())
            self.assertEqual(self.db.payments(), [])
            self.assertEqual(self.db.status(self.a)["state"], "pending")
        with patch("membership.time.time", return_value=end - 1):
            self.db.login(name, self.pw)
            self.assertEqual(Store(self.path).status(name), status)
        with patch("membership.time.time", return_value=end):
            self.db.login(name, self.pw)
            with self.assertRaisesRegex(ValueError, "이미 사용"):
                self.db.register("  FIRST  ", self.pw)
            self.assertEqual(self.db.status(name), dict(status, active=False))
        with self.db._db() as db:
            rows = db.execute("SELECT name,plan,created,previous_state,expires FROM pass_grants")
            self.assertEqual([tuple(row) for row in rows], [(name, "week", start, "new", end)])

    def test_member_status_reads_committed_trial_while_another_connection_writes(self):
        name = self.db.register("reader", self.pw)
        expected = self.db.member_status(name)
        self.assertTrue(expected["active"])
        self.assertIn("trial_start", expected)
        connect = sqlite3.connect
        with self.db._db(True) as writer:
            writer.execute("UPDATE members SET state='suspended' WHERE name=?", (name,))
            # Fail immediately if a read tries to acquire a second write lock.
            with patch("membership.sqlite3.connect", side_effect=lambda path, **kw: connect(path, timeout=0)):
                self.assertEqual(self.db.member_status(name), expected)
        self.assertEqual(self.db.member_status(name), dict(expected, state="suspended", active=False))

    def test_concurrent_signup_and_manual_extension(self):
        def attempt(name):
            try:
                return self.db.register(name, self.pw)
            except ValueError:
                return None

        start = when("2027-01-24 10:00:00")
        with patch("membership.time.time", return_value=start):
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(attempt, ("join", "Join", " JOIN ")))
            self.assertCountEqual(results, ["join", None, None])
            end = start + 7 * 86400
            self.assertEqual(self.db.status("join")["expires"], end)
            with self.db._db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM pass_grants").fetchone()[0], 1)
            extended = self.db.grant("join", "month", "approved", end)
            self.assertEqual(extended, when("2027-02-28 10:00:00"))
            user = self.db.member_status("join")
            self.assertEqual((user["trial_start"], user["trial_end"], user["expires"]),
                             (start, end, extended))

    def upgrade(self):
        # Recreate the immediately preceding schema without changing the accounts.
        with self.db._db(True) as db:
            db.execute("ALTER TABLE members DROP COLUMN trial_due")
        self.db = Store(self.path)

    def test_legacy_trial_only_on_first_member_visit(self):
        self.db.set_state(self.a, "approved")
        self.upgrade()
        before = dict(name=self.a, state="approved", active=False, expires=0, plan="")
        self.assertEqual(self.db.status(self.a), before)
        self.assertEqual(self.db.users(), [before])
        self.assertFalse(self.db.users(preview=True)[0]["active"])
        start = when("2028-02-24 23:59:59")
        end = start + 604800
        with patch("membership.time.time", return_value=start):
            with ThreadPoolExecutor(max_workers=6) as pool:
                visits = list(pool.map(self.db.member_status, [self.a] * 6))
            expected = dict(before, active=True, plan="week", expires=end,
                            trial_start=start, trial_end=end)
            self.assertEqual(visits, [expected] * 6)
            self.assertEqual(self.db.payments(), [])
            with self.db._db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM pass_grants").fetchone()[0], 1)
        with patch("membership.time.time", return_value=end):
            self.assertEqual(Store(self.path).member_status(self.a), dict(expected, active=False))
            extended = self.db.grant(self.a, "year", "approved", end)
            self.assertEqual(self.db.member_status(self.a), dict(expected, plan="year", expires=extended))

    def test_legacy_trial_exclusions(self):
        with self.db._db(True) as db:
            db.executemany("INSERT INTO members(name,salt,digest,rounds,state,expires,created,plan) "
                           "VALUES(?,X'01',X'02',1,?,?,0,?)",
                           [("suspended", "suspended", 0, ""), ("expired", "approved", 100, "month"),
                            ("forever", "approved", 0, "lifetime"), ("paid", "approved", 0, ""),
                            ("manual", "approved", 0, ""), ("later", "approved", 0, ""),
                            ("ordered", "approved", 0, "")])
            db.execute("INSERT INTO payments(name,amount,state,created) VALUES('paid',19900,'confirmed',1)")
            db.execute("INSERT INTO pass_grants(name,plan,created,previous_state,previous_plan,"
                       "previous_expires,expires) VALUES('manual','week',1,'approved','',0,604801)")
        self.upgrade()
        for name in (self.a, "suspended", "expired", "forever", "paid", "manual"):
            self.assertEqual(self.db.member_status(name), self.db.status(name))
            self.db.set_state(name, "approved")
        self.db.grant("later", "week", "approved", 0)
        self.db.confirm(self.db.request_payment("ordered"))
        self.db = Store(self.path)
        for user in self.db.users():
            self.assertEqual(self.db.member_status(user["name"]), user)
        for name in (self.a, "suspended", "paid", "manual"):
            self.assertFalse(self.db.status(name)["active"])

    def test_legacy_trial_write_failure_is_retryable(self):
        self.db.set_state(self.a, "approved")
        self.upgrade()
        with self.db._db(True) as db:
            db.execute("CREATE TRIGGER fail_record BEFORE INSERT ON pass_grants "
                       "BEGIN SELECT RAISE(ABORT, 'ledger error'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "ledger error"):
            self.db.member_status(self.a)
        self.assertEqual(self.db.status(self.a)["expires"], 0)
        with self.db._db(True) as db:
            db.execute("DROP TRIGGER fail_record")
        self.assertTrue(self.db.member_status(self.a)["active"])

    def test_failed_trial_record_rolls_back_signup(self):
        with self.db._db(True) as db:
            db.execute("CREATE TRIGGER fail_record BEFORE INSERT ON pass_grants "
                       "BEGIN SELECT RAISE(ABORT, 'ledger error'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "ledger error"):
            self.db.register("newbie", self.pw)
        self.assertEqual([user["name"] for user in self.db.users()], [self.a])

    def test_invalid_pass(self):
        for plan in ("", "unknown", True, None, ["month"]):
            with self.assertRaises(ValueError):
                self.db.grant(self.a, plan, "pending", 0)
        self.assertEqual(self.db.status(self.a)["state"], "pending")

    def test_custom_days_stack_preserve_trial_and_restart_after_expiry(self):
        with patch("membership.time.time", return_value=when("2028-02-21 18:15:31")):
            name = self.db.register("trial_user", self.pw)
            trial = self.db.member_status(name)
            start = trial["expires"]
            end = self.db.grant(name, "custom", "approved", start, days=1)
            self.assertEqual(end, when("2028-02-29 18:15:31"))
            self.assertEqual(self.db.member_status(name)["trial_end"], start)
            with self.assertRaises(ValueError):
                self.db.grant(name, "custom", "approved", start, days=1)
        with patch("membership.time.time", return_value=end + 123):
            renewed = self.db.grant(name, "custom", "approved", end, days=3650)
            self.assertEqual(renewed, end + 123 + 3650 * 86400)
            self.assertEqual(self.db.status(name)["plan"], "days:3650")
            self.assertEqual(self.db.payments(), [])
            with self.db._db() as db:
                records = db.execute("SELECT plan,previous_plan,previous_expires,expires "
                                     "FROM pass_grants WHERE name=? ORDER BY id", (name,)).fetchall()
            self.assertEqual([tuple(r) for r in records[1:]], [
                ("days:1", "week", start, end), ("days:3650", "days:1", end, renewed)])

    def test_custom_days_validation_and_ineligible_members(self):
        for days in (None, True, False, 0, -1, 3651, 1.0, "14", [], {}):
            with self.subTest(days=days), self.assertRaises(ValueError):
                self.db.grant(self.a, "custom", "pending", 0, days=days)
        for plan in ("days:10", "week", "month", "year", "lifetime"):
            with self.assertRaises(ValueError):
                self.db.grant(self.a, plan, "pending", 0, days=10)
        self.assertEqual(self.db.status(self.a)["state"], "pending")
        self.db.set_state(self.a, "suspended")
        with self.assertRaises(ValueError):
            self.db.grant(self.a, "custom", "suspended", 0, days=10)
        self.db.set_state(self.a, "approved")
        self.db.grant(self.a, "lifetime", "approved", 0)
        with self.assertRaises(ValueError):
            self.db.grant(self.a, "custom", "approved", 0, days=10)
        self.assertEqual(self.db.status(self.a)["plan"], "lifetime")

    def test_grant_calendar_and_expired_pass(self):
        with patch("membership.time.time", return_value=when("2028-01-24 00:01:12")):
            first = self.db.grant(self.a, "week", "pending", 0)
            self.assertEqual(first, when("2028-01-31 00:01:12"))
            self.assertTrue(self.db.status(self.a)["active"])
            self.assertEqual(self.db.status(self.a)["plan"], "week")
            second = self.db.grant(self.a, "month", "approved", first)
            self.assertEqual(second, when("2028-02-29 00:01:12"))
            third = self.db.grant(self.a, "year", "approved", second)
            self.assertEqual(third, when("2029-02-28 00:01:12"))
        with patch("membership.time.time", return_value=third + 17):
            self.assertFalse(self.db.status(self.a)["active"])
            self.assertEqual(self.db.grant(self.a, "week", "approved", third), third + 17 + 604800)
            self.assertEqual(self.db.payments(), [])
            self.db.confirm(self.db.request_payment(self.a))
            self.assertEqual(self.db.status(self.a)["plan"], "month")

    def test_lifetime_payment_and_suspension(self):
        self.db.set_state(self.a, "approved")
        pid = self.db.request_payment(self.a)
        with self.assertRaisesRegex(ValueError, "가상 결제"):
            self.db.grant(self.a, "lifetime", "approved", 0)
        self.db.reject(pid)
        self.assertEqual(self.db.grant(self.a, "lifetime", "approved", 0), 0)
        with self.assertRaises(ValueError):
            self.db.request_payment(self.a)
        for kind in ("week", "lifetime"):
            with self.assertRaises(ValueError):
                self.db.grant(self.a, kind, "approved", 0)
        with self.db._db(True) as db:
            # A legacy pending request must never overwrite lifetime access.
            pid = db.execute("INSERT INTO payments(name,amount,created) VALUES(?,?,?)",
                             (self.a, 19900, 1)).lastrowid
        with self.assertRaises(ValueError):
            self.db.confirm(pid)
        with patch("membership.time.time", return_value=when("2100-03-01 12:00:00")):
            self.assertTrue(Store(self.path).status(self.a)["active"])
            self.db.set_state(self.a, "suspended")
            self.assertFalse(self.db.status(self.a)["active"])
            self.db.set_state(self.a, "approved")
            self.assertTrue(self.db.status(self.a)["active"])
            self.assertEqual(self.db.status(self.a)["plan"], "lifetime")

    def test_stale_and_concurrent_grant(self):
        self.db.set_state(self.a, "suspended")
        with self.assertRaises(ValueError):
            self.db.grant(self.a, "week", "suspended", 0)
        self.db.set_state(self.a, "approved")
        for state, expiry in (("pending", 0), ("approved", False), ("approved", 1)):
            with self.assertRaises(ValueError):
                self.db.grant(self.a, "month", state, expiry)

        def attempt(_):
            try:
                return self.db.grant(self.a, "month", "approved", 0)
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = [t for t in pool.map(attempt, range(6)) if t is not None]
        self.assertEqual(outcomes, [self.db.status(self.a)["expires"]])
        with self.db._db() as db:
            ledger = db.execute("SELECT name,previous_expires,expires FROM pass_grants").fetchall()
            self.assertEqual([tuple(row) for row in ledger], [(self.a, 0, outcomes[0])])

    def test_existing_database_migration(self):
        old = self.path.parent / "legacy.db"
        with sqlite3.connect(old) as conn:
            conn.execute("CREATE TABLE members(name TEXT PRIMARY KEY,salt BLOB,digest BLOB,"
                         "rounds INTEGER,state TEXT,expires INTEGER,created INTEGER)")
            conn.executemany("INSERT INTO members VALUES(?,X'01',X'02',1,?,?,0)",
                             [("alice", "approved", 5000), ("bob", "pending", 0),
                              ("carl", "suspended", 5000)])
        conn.close()
        with patch("membership.time.time", return_value=1000):
            store = Store(old)
            self.assertEqual(store.status("alice")["plan"], "month")
            self.assertTrue(store.status("alice")["active"])
            self.assertFalse(store.status("carl")["active"])
            self.assertEqual(store.status("bob")["plan"], "")
            store.grant("alice", "week", "approved", 5000)
            self.assertEqual(Store(old).status("alice")["plan"], "week")


if __name__ == "__main__":
    unittest.main()
