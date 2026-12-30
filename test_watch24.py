"""Deterministic tests of the development tracker. No live requests or member data."""
from datetime import datetime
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
