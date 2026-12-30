"""Deterministic tests of the development tracker. No live requests or member data."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from membership import Store
from test_video_lookup import CID, ID, video
from watch24 import Watch24


T0 = int(datetime.fromisoformat("2026-12-30T12:09:00+09:00").timestamp())
HOUR = 3600
DAY = 24 * HOUR
OTHER = "b0000000000"


class Watch24Test(unittest.TestCase):
    def test_queue_caps_unique_shared_ids_and_per_actor(self):
        for i in range(50):
            self.watch.start("actor" + str(i // 5), f"v{i:010}", CID, T0)
        with self.assertRaisesRegex(ValueError, "5편"):
            self.watch.start("actor0", "v0000000005", CID, T0)
        with self.assertRaisesRegex(ValueError, "영상 수"):
            self.watch.start("another", "v0000000050", CID, T0)
        self.watch.start("another", "v0000000000", CID, T0)
        self.watch.run_due(T0 + HOUR)
        self.fetch.assert_called_once()
        self.assertEqual(len(set(self.fetch.call_args.args[1])), 50)

    def test_daily_limit_leaves_empty_history_and_defers_next_read(self):
        from video_lookup import _Limit
        self.watch.start("ann", ID, CID, T0)
        self.fetch.side_effect = _Limit()
        self.watch.run_due(T0 + HOUR)
        self.watch.run_due(T0 + HOUR + 60)
        self.fetch.assert_called_once()
        self.assertEqual(self.ticks(), [])
        item, = self.watch.list_for("ann", T0 + HOUR + 60)
        self.assertEqual((item["status"], item["next_at"]), ("limited", T0 + 2 * HOUR))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "tracker.sqlite"
        self.store = Store(self.path)
        block = patch("video_lookup._fetch", side_effect=AssertionError("network disabled"))
        self.addCleanup(block.stop)
        self.network = block.start()
        reads = patch("watch24._videos", return_value=[video()])
        self.addCleanup(reads.stop)
        self.fetch = reads.start()
        self.watch = Watch24(self.store, "mock")

    def tearDown(self):
        self.network.assert_not_called()

    def ticks(self):
        with self.store._db() as db:
            return [tuple(row) for row in db.execute(
                "SELECT vid,cid,stamp,views FROM public_short_ticks ORDER BY stamp,vid")]

    def coverage(self, now, expected, *, who="ann", watch=None):
        item, = (watch or self.watch).list_for(who, now)
        counts = tuple(item[k] for k in ("captured", "missed", "remaining", "unknown"))
        self.assertEqual(counts, expected)
        self.assertEqual(sum(counts), 24)
        return item

    def test_full_day_two_members_one_batch_per_hour_with_restarts(self):
        for actor in ("ann", "ben"):
            self.watch.start(actor, ID, CID, T0)
        self.coverage(T0, (0, 0, 24, 0))
        expected = []
        for h in range(1, 25):
            worker = Watch24(Store(self.path), "mock") if h in (8, 16, 24) else self.watch
            now = T0 + h*HOUR + (17*h % 60)
            self.fetch.return_value = [video(views=str(100+h))]
            self.assertEqual(worker.run_due(now), 1)
            self.assertEqual(self.watch.run_due(now + 1), 0)
            self.assertEqual(self.fetch.call_count, h)
            self.assertEqual(list(self.fetch.call_args.args[1]), [ID])
            stamp = datetime.fromtimestamp(now, timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S")
            expected.append((ID, CID, stamp, 100+h))
            for actor in ("ann", "ben"):
                item = self.coverage(now, (h, 0, 24-h, 0), who=actor)
                self.assertEqual((item["checked"], item["last_status"]), (now, "ok"))
                self.assertEqual(item["status"], "done" if h == 24 else "ok")
        self.assertEqual(self.ticks(), expected)
        reboot = Watch24(Store(self.path), "mock")
        self.coverage(T0+DAY+HOUR, (24, 0, 0, 0), watch=reboot)
        self.assertEqual(reboot.run_due(T0 + DAY + HOUR), 0)
        self.assertEqual(reboot.list_for("ann", T0 + 2*DAY), [])
        reboot.run_due(T0 + 2*DAY)
        with self.store._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM shortpa_watch24_progress").fetchone()[0], 0)
        self.assertEqual(self.fetch.call_count, 24)

    def test_full_day_failures_and_server_gap_never_credit_other_readings(self):
        from video_lookup import _Limit
        self.watch.start("ann", ID, CID, T0)
        last = 0
        captured = 0
        for h in range(1, 25):
            now = T0 + h*HOUR + 15
            if 4 <= h <= 7:
                continue
            failure = _Limit() if h in (3, 24) else OSError("mock") if h == 12 else None
            self.fetch.side_effect = failure
            self.assertEqual(self.watch.run_due(now), int(not failure))
            if not failure:
                captured += 1
                last = now
            item = self.coverage(now, (captured, h-captured, 24-h, 0))
            self.assertEqual(item["checked"], last)
            self.assertEqual(item["last_status"], "limited" if h in (3, 24) else
                             "delayed" if h == 12 else "ok")
        self.assertEqual((self.fetch.call_count, len(self.ticks())), (20, 17))
        self.assertEqual(item["status"], "done")
        self.assertEqual(self.watch.run_due(T0 + DAY + 120), 0)
        self.watch.start("ann", ID, CID, T0 + DAY + 121)
        self.coverage(T0 + DAY + 121, (0, 0, 24, 0))

    def test_overlapping_lease_expiry_cannot_write_twice(self):
        self.watch.start("ann", ID, CID, T0)
        other = Watch24(Store(self.path), "mock")
        def late(*args):
            self.assertEqual(other.run_due(T0+HOUR+299), 0)
            self.fetch.side_effect = None
            self.fetch.return_value = [video(views="215")]
            self.assertEqual(other.run_due(T0+HOUR+300), 1)
            return [video(views="112")]
        self.fetch.side_effect = late
        self.assertEqual(self.watch.run_due(T0+HOUR), 0)
        self.assertEqual(self.fetch.call_count, 2)
        self.assertEqual([row[-1] for row in self.ticks()], [215])
        self.coverage(T0+HOUR+301, (1, 0, 23, 0))

    def test_old_queue_keeps_only_provable_success_and_unknown_slots(self):
        self.watch.start("ann", ID, CID, T0)
        # Simulate a legacy row. A second member's tick is not evidence of a
        # successful request for this job.
        with self.store._db(True) as db:
            db.execute("DROP TABLE shortpa_watch24_progress")
            db.execute("UPDATE shortpa_watch24 SET checked=?,next_at=?,status='ok'", (T0+4*HOUR, T0+5*HOUR))
            db.execute("INSERT INTO public_short_ticks VALUES(?,?,?,?)", (ID,CID,"2026-12-30 13:09:00",95))
        reboot = Watch24(Store(self.path), "mock")
        self.coverage(T0+4*HOUR, (1, 0, 20, 3), watch=reboot)
        self.assertEqual(reboot.run_due(T0+5*HOUR), 1)
        self.coverage(T0+5*HOUR, (2, 0, 19, 3), watch=Watch24(Store(self.path), "mock"))

    def test_last_slot_grace_boundary_and_unavailable(self):
        self.watch.start("ann", ID, CID, T0)
        grace_end = T0 + DAY + 600
        self.coverage(grace_end, (0, 23, 1, 0))
        item = self.coverage(grace_end+1, (0, 24, 0, 0))
        self.assertEqual((item["status"], item["last_status"]), ("done", "missed"))
        self.watch.run_due(grace_end+1)
        self.fetch.assert_not_called()
        self.watch.start("ann", ID, CID, grace_end+2)
        self.fetch.return_value = []
        self.watch.run_due(grace_end+2+HOUR)
        item = self.coverage(grace_end+2+HOUR, (0, 24, 0, 0))
        self.assertEqual((item["status"], item["last_status"]), ("unavailable", "unavailable"))

    def test_reject_invalid_inputs_and_absent_key_before_network(self):
        for vid, cid in [("bad", CID), (ID + "\n", CID), (ID, "UCx"), ("https://youtu.be/" + ID, CID)]:
            with self.subTest(vid=vid, cid=cid), self.assertRaises(ValueError):
                self.watch.start("ann", vid, cid, T0)
        with self.assertRaises(ValueError):
            Watch24(self.store, "").start("ann", ID, CID, T0)
        self.assertEqual(self.watch.list_for("ann", T0), [])
        self.fetch.assert_not_called()

    def test_hourly_dedup_and_isolated_stop(self):
        for actor in ("ann", "ben"):
            self.watch.start(actor, ID, CID, T0)
        self.assertEqual(self.watch.list_for("cam", T0), [])
        active, = self.watch.list_for("ann", T0)
        self.assertEqual((active["vid"], active["started"], active["until"], active["next_at"]),
                         (ID, T0, T0 + DAY, T0 + HOUR))
        self.watch.run_due(T0 + HOUR - 1)
        self.fetch.assert_not_called()
        self.watch.run_due(T0 + HOUR)
        self.watch.run_due(T0 + HOUR + 1)
        self.fetch.assert_called_once()
        self.assertEqual(list(self.fetch.call_args.args[1]), [ID])
        self.assertEqual(self.ticks(), [(ID, CID, "2026-12-30 13:09:00", 100)])
        self.watch.stop("ann", ID)
        self.watch.stop("ann", ID)
        self.assertEqual(self.watch.list_for("ann", T0 + HOUR), [])
        self.assertEqual([r["vid"] for r in self.watch.list_for("ben", T0 + HOUR)], [ID])
        self.fetch.return_value = [video(views="145")]
        self.watch.run_due(T0 + 2 * HOUR)
        self.assertEqual([r[3] for r in self.ticks()], [100, 145])
        self.watch.stop("ben", ID)
        self.watch.run_due(T0 + 3 * HOUR)
        self.assertEqual(self.fetch.call_count, 2)

    def test_restart_and_missed_intervals_do_not_fabricate_history(self):
        self.watch.start("ann", ID, CID, T0)
        reboot = Watch24(Store(self.path), "mock")
        self.assertEqual(reboot.list_for("ann", T0)[0]["started"], T0)
        late = T0 + 5 * HOUR + 90
        reboot.run_due(late)
        reboot.run_due(late + 1)
        self.fetch.assert_called_once()
        self.assertEqual(self.ticks(), [(ID, CID, "2026-12-30 17:10:30", 100)])
        self.assertGreater(reboot.list_for("ann", late)[0]["next_at"], late)

    def test_ignore_other_channels_unknown_ids_nonpublic_and_nonshorts(self):
        invalid = [
            video(cid="UC" + "z"*22), video(OTHER), video(privacy="private"),
            video(privacy="unlisted"), video(views=None),
            dict(video(), player=dict(embedWidth=720, embedHeight=405)),
            dict(video(), liveStreamingDetails={"actualStartTime": "2026-12-24"}),
        ]
        for i, clip in enumerate(invalid):
            with self.subTest(i=i):
                actor = "viewer" + str(i)
                vid = "v" + str(i).zfill(10)
                if clip["id"] == ID:
                    clip["id"] = vid
                self.watch.start(actor, vid, CID, T0)
                self.fetch.return_value = [clip]
                self.watch.run_due(T0 + HOUR)
                self.assertEqual(self.ticks(), [])
                self.watch.stop(actor, vid)
        self.assertEqual(self.fetch.call_count, len(invalid))

    def test_request_failure_does_not_invent_zero_or_replay_requests(self):
        self.watch.start("ann", ID, CID, T0)
        self.fetch.side_effect = RuntimeError("secret-test-message")
        self.watch.run_due(T0 + HOUR)
        self.watch.run_due(T0 + HOUR + 1)
        self.fetch.assert_called_once()
        self.assertEqual(self.ticks(), [])
        self.assertNotIn("secret-test-message", str(self.watch.list_for("ann", T0 + HOUR)))

    def test_last_read_grace_and_expiry(self):
        self.watch.start("ann", ID, CID, T0)
        self.watch.run_due(T0 + DAY + 60)
        self.fetch.assert_called_once()
        self.assertEqual(self.ticks(), [(ID, CID, "2026-12-31 12:10:00", 100)])
        self.watch.run_due(T0 + DAY + HOUR)
        self.fetch.assert_called_once()
        self.assertEqual(self.watch.list_for("ann", T0 + DAY + HOUR)[0]["status"], "done")
        self.assertEqual(self.watch.list_for("ann", T0 + 2 * DAY + HOUR), [])

    def test_past_grace_does_not_poll(self):
        self.watch.start("ann", ID, CID, T0)
        self.watch.run_due(T0 + DAY + 601)
        self.fetch.assert_not_called()
        self.assertEqual(self.ticks(), [])
        self.assertEqual(self.watch.list_for("ann", T0 + DAY + 601)[0]["status"], "done")

    def test_repeated_start_does_not_reset_due_and_batch_keeps_real_zero(self):
        self.watch.start("ann", ID, CID, T0)
        self.watch.start("ann", OTHER, CID, T0)
        self.watch.start("ann", ID, CID, T0 + 100)
        self.fetch.return_value = [video(OTHER, views="0"), video(views="125")]
        self.watch.run_due(T0 + HOUR)
        self.fetch.assert_called_once()
        self.assertCountEqual(self.fetch.call_args.args[1], [ID, OTHER])
        self.assertEqual([(r[0], r[-1]) for r in self.ticks()], [(ID, 125), (OTHER, 0)])
        self.assertTrue(all(r["checked"] == T0 + HOUR
                            for r in self.watch.list_for("ann", T0 + HOUR)))

    def test_cancellation_while_a_request_is_in_flight_discards_that_observation(self):
        self.watch.start("ann", ID, CID, T0)
        def cancel_then_respond(*args):
            self.watch.stop("ann", ID)
            return [video()]
        self.fetch.side_effect = cancel_then_respond
        self.watch.run_due(T0 + HOUR)
        self.fetch.assert_called_once()
        self.assertEqual(self.ticks(), [])
        self.assertEqual(self.watch.list_for("ann", T0 + HOUR), [])


if __name__ == "__main__":
    unittest.main()
