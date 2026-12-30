"""Offline coverage for shared Shorts measurements and per-member channel feeds."""
import copy
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from membership import Store
import momentum as m


NOW = int(datetime.fromisoformat("2026-12-28T17:00:00+09:00").timestamp())
H = m.HOUR
PUBLISHED = "2026-12-26T07:00:00Z"


def vid(i):
    return f"{i:011d}"


def cid(i):
    return f"UC{i:022d}"


def video(i, views=200, subs=9000, age=2):
    return [vid(i), "테스트 영상", f"채널 {i}", views, 30, m.clock(NOW-age*H),
            m.clock(NOW-48*H), 20, "", subs, PUBLISHED, 10, 2, "KR", cid(i)]


def member(rows, now=NOW):
    return dict(rows=rows, count=len(rows), server_time=now, timeline={}, growth24={},
                video_formats={}, marks={"c": []}, channel_map={}, watch_ids={})


def fake_api(key, endpoint, **options):
    ids = options["id"].split(",")
    if endpoint == "channels":
        return [dict(id=c, statistics=dict(subscriberCount="10000", hiddenSubscriberCount=c == cid(2)))
                for c in ids]
    if endpoint != "videos":
        raise AssertionError(endpoint)
    return [dict(id=v, snippet=dict(channelId=cid(int(v)), publishedAt=PUBLISHED,
                                    liveBroadcastContent="live" if v == vid(3) else "none"),
                 statistics=dict(viewCount="bad" if v == vid(4) else "1000500",
                                 likeCount="0" if v == vid(2) else "9123",
                                 commentCount=None if v == vid(2) else "456"),
                 contentDetails=dict(duration="PT30S"),
                 player=dict(embedHeight="720", embedWidth="405")) for v in ids]


class MomentumTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "test.sqlite3")
        for target, kwargs in (("momentum.time.time", {"return_value": NOW}),
                               ("momentum._fetch", {"side_effect": fake_api})):
            mock = patch(target, **kwargs)
            self.addCleanup(mock.stop)
            handle = mock.start()
            if target == "momentum._fetch":
                self.fetch = handle

    def test_priority_includes_due_and_small_channels_with_budget(self):
        regular = [video(i, 1000+i) for i in range(120)]
        special = [video(121, 1_000_000, 10_000), video(122, 1_000_000, 10_001),
                   video(123, age=24), video(124), video(125, age=24), video(126, age=24)]
        formats = {r[0]: [30, "short"] for r in regular}
        formats.update({vid(125): [30, "regular"], vid(126): [30, "live"]})
        selected = m.prioritize(regular+special, formats, {vid(124): [(m.clock(NOW-24*H), 90)]}, NOW)
        self.assertEqual(len(selected), 100)
        self.assertEqual(len(set(selected)), len(selected))
        self.assertTrue({vid(119), vid(121), vid(123), vid(124)}.issubset(selected))
        self.assertTrue({vid(122), vid(125), vid(126)}.isdisjoint(selected))

    def test_refresh_coalesces_requests_persists_and_expires(self):
        rows = [video(i) for i in range(100)]
        formats = {r[0]: [30, "short"] for r in rows}
        pulse = m.Pulse(self.store, "mock")
        with patch("momentum.threading.Thread") as thread:
            self.assertEqual(pulse.read(rows, formats, {}), ({}, 0))
            pulse.read(rows, formats, {})
            thread.assert_called_once()
            work = thread.call_args.kwargs
            work["target"](*work["args"])
            snapshot, stamp = pulse.read(rows, formats, {})
            self.assertEqual(thread.call_count, 1)
            self.assertEqual(stamp, NOW)
        self.assertEqual([call.args[1] for call in self.fetch.call_args_list],
                         ["videos", "videos", "channels", "channels"])
        for call in self.fetch.call_args_list:
            self.assertLessEqual(len(call.kwargs["id"].split(",")), 50)
        self.assertEqual(snapshot[vid(1)][0]["subs"], 10_000)
        self.assertIn("statistics(viewCount,likeCount,commentCount)", self.fetch.call_args_list[0].kwargs["fields"])
        self.assertIsNone(snapshot[vid(2)][0]["subs"])
        self.assertNotIn(vid(3), snapshot)
        self.assertNotIn(vid(4), snapshot)
        restored = m.Pulse(self.store, "")
        self.assertEqual(restored.stamp, NOW)
        self.assertEqual(restored.snapshot[vid(1)][0]["views"], 1_000_500)
        self.assertEqual(restored.snapshot[vid(1)][0]["likes"], 9123)
        self.assertEqual(restored.snapshot[vid(1)][0]["comments"], 456)
        restored._restore(NOW+33*H+1)
        self.assertEqual(restored.snapshot, {})
        self.assertEqual(restored.stamp, 0)

    def test_existing_pulse_table_upgrades_in_place_and_preserves_observations(self):
        with self.store._db(True) as db:
            db.execute("CREATE TABLE public_pulse (vid TEXT, stamp INTEGER, views INTEGER, seconds INTEGER, "
                       "kind TEXT, subs INTEGER, cid TEXT, published TEXT, PRIMARY KEY(vid, stamp))")
            db.execute("INSERT INTO public_pulse VALUES(?,?,?,?,?,?,?,?)",
                       (vid(1), NOW-H, 246, 30, "short", 9000, cid(1), PUBLISHED))
        pulse = m.Pulse(self.store, "mock")
        old = member([video(1)])
        m.merge_pulse(old, pulse.snapshot, {}, NOW)
        self.assertEqual(old["rows"][0][3], 246)
        self.assertEqual(old["rows"][0][11:13], [None, None])
        pulse._refresh([video(1)], {vid(1): [30,"short"]}, {}, NOW)
        readings = m.Pulse(self.store, "").snapshot[vid(1)]
        self.assertEqual([(r["views"], r["likes"], r["comments"]) for r in readings],
                         [(246, None, None), (1_000_500, 9123, 456)])

    def test_recent_hourly_history_survives_dense_pulse_and_upload_updates(self):
        row = video(1, views=100, age=48)
        row[6:8] = [m.clock(NOW-72*H), 32]
        current = member([row])
        snapshot = {vid(1): [dict(stamp=NOW-i*600, views=2000-i, seconds=30, kind="short",
                                      published=PUBLISHED, cid=cid(1), likes=20, comments=10)
                              for i in reversed(range(193))]}
        m.merge_pulse(current, snapshot, {}, NOW)
        expected = [(m.clock(NOW-i*H), 2000-i*6) for i in reversed(range(25))]
        self.assertEqual(current["timeline"][vid(1)][-25:], expected)
        self.assertEqual(current["timeline"][vid(1)][0], (row[6],32))
        feed = {cid(1): {"stamp": m.clock(NOW), "videos": [
            [vid(1), "쇼츠", 2000, 30, PUBLISHED, "short", 20, 10]]}}
        with self.store._db(True) as db:
            db.execute("CREATE TABLE public_uploads(vid TEXT, stamp TEXT, views INTEGER, PRIMARY KEY(vid, stamp))")
            db.executemany("INSERT INTO public_uploads VALUES(?,?,?)",
                           [(vid(1), m.clock(NOW-i*600), 2000-i) for i in range(193)])
        m.append_uploads(current, {cid(1): "채널 1"}, feed, self.store)
        self.assertEqual(len(current["timeline"][vid(1)]), 30)
        self.assertEqual(current["timeline"][vid(1)][-25:], expected)
        self.assertEqual(current["timeline"][vid(1)][0], (row[6],32))
        self.assertEqual(current["rows"][0][11:13], [20,10])

    def test_failure_keeps_previous_measurement_and_unlocks(self):
        rows, formats = [video(1)], {vid(1): [30, "short"]}
        pulse = m.Pulse(self.store, "mock")
        pulse._refresh(rows, formats, {}, NOW-2*H)
        self.fetch.side_effect = ValueError("quota")
        pulse.running = True
        pulse._refresh(rows, formats, {}, NOW)
        self.assertFalse(pulse.running)
        self.assertEqual(pulse.stamp, NOW-2*H)
        self.assertEqual(pulse.snapshot[vid(1)][0]["views"], 1_000_500)
        self.assertEqual(pulse.status()["state"], "delayed")

    def test_fast_leading_group_and_subscriber_cache_share_a_persistent_budget(self):
        rows = [video(i) for i in range(100)]
        formats = {r[0]: [30, "short"] for r in rows}
        pulse = m.Pulse(self.store, "mock")
        for age in (600, 300, 0):
            pulse._refresh(rows, formats, {}, NOW-age)
        self.assertEqual([len(c.kwargs["id"].split(",")) for c in self.fetch.call_args_list
                          if c.args[1] == "videos"], [50, 50, 50, 50, 50])
        self.assertEqual(sum(c.args[1] == "channels" for c in self.fetch.call_args_list), 2)
        self.assertEqual(pulse.status(), dict(state="ready", size=98, interval=300, last=NOW))
        self.assertEqual(len(pulse.snapshot[vid(1)]), 3)
        self.assertEqual(len(pulse.snapshot[vid(99)]), 2)
        self.assertEqual(pulse.snapshot[vid(1)][-1]["subs"], 10000)
        restored = m.Pulse(self.store, "mock")
        # NOW is Pacific midnight. Only the two most recent calls count today.
        with patch("momentum.PULSE_CALLS", 2):
            restored._refresh(rows, formats, {}, NOW+300)
            self.assertEqual(restored.status()["state"], "limited")
            self.assertEqual(restored.stamp, NOW)
            self.assertEqual(self.fetch.call_count, 7)

    def test_second_batch_timeout_preserves_the_first_batch(self):
        rows = [video(i) for i in range(100)]
        pulse = m.Pulse(self.store, "mock")
        self.fetch.side_effect = [fake_api("mock", "videos", id=",".join(vid(i) for i in range(50))),
                                  ValueError("delayed")]
        pulse._refresh(rows, {r[0]: [30,"short"] for r in rows}, {}, NOW)
        self.assertEqual(pulse.status()["state"], "partial")
        self.assertEqual(pulse.status()["size"], 48)
        self.assertEqual(len(pulse.snapshot), 48)
        self.assertEqual(self.fetch.call_count, 2)

    def test_url_reconciles_windows_and_preserves_closest_actual_interval(self):
        row = video(1, views=10000, age=0)
        row[6:8] = [m.clock(NOW-720*H), 100]
        data = member([row])
        stamp, week, month = row[5], m.clock(NOW-168*H), row[6]
        old = m.clock(NOW-10*60)
        archive = {"7d": {vid(1): [8600, week, old]}, "30d": {vid(1): [9500, month, old]}}
        data["window_growth"] = archive
        data["timeline"][vid(1)] = [(m.clock(NOW-24*H), 4000), (old,9600), (stamp,10000)]
        recent = [[m.clock(NOW-300), 10010], [stamp,10000]]
        m.refresh_growth(data, dict(row=row, recent=recent))
        self.assertEqual(data["ticks"][vid(1)], [-10,recent[0][0],stamp])
        self.assertEqual(data["growth24"][vid(1)][0], 6000)
        self.assertEqual(data["window_growth"]["7d"][vid(1)], [9000,week,stamp])
        self.assertEqual(data["window_growth"]["30d"][vid(1)], [9900,month,stamp])
        self.assertEqual(archive["7d"][vid(1)], [8600, week, old])
        data["server_time"] = NOW+6*H+1
        m.refresh_growth(data)
        self.assertEqual(data["growth24"], {})
        self.assertEqual(data["window_growth"], {"7d":{}, "30d":{}})

    def test_thinning_does_not_turn_five_minutes_into_an_hour(self):
        current = member([video(1, views=100, age=48)])
        snapshot = {vid(1): [dict(stamp=NOW-i*300, views=2000-i*3, seconds=30, kind="short",
                            published=PUBLISHED, cid=cid(1)) for i in reversed(range(385))]}
        m.merge_pulse(current, snapshot, {}, NOW)
        m.refresh_growth(current)
        self.assertEqual(current["ticks"][vid(1)], [3, m.clock(NOW-300),m.clock(NOW)])
        self.assertEqual(current["growth24"][vid(1)][0], 864)
        self.assertLessEqual(len(current["timeline"][vid(1)]), 30)

    def test_merge_uses_actual_window_and_does_not_modify_shared_inputs(self):
        rows = [video(1), video(2), video(3), video(4), video(5)]
        original = copy.deepcopy(rows)
        first, other = member(rows), member(rows)
        shared_chart = [(m.clock(NOW-25*H), 300), (m.clock(NOW-24*H), 400)]
        first["timeline"][vid(1)] = other["timeline"][vid(1)] = shared_chart
        archive = {vid(3): [750, m.clock(NOW-26*H), m.clock(NOW-2*H)],
                   vid(4): [900, m.clock(NOW-31*H), m.clock(NOW-7*H)],
                   vid(5): [850, m.clock(NOW-23*H), m.clock(NOW+H)]}
        pulse = m.Pulse(self.store, "mock")
        pulse._refresh(rows[:2], {r[0]: [30, "short"] for r in rows[:2]}, {}, NOW)
        m.merge_pulse(first, pulse.snapshot, archive, NOW)
        self.assertEqual(first["growth24"], {
            vid(1): [1_000_100, m.clock(NOW-24*H), m.clock(NOW)], vid(3): archive[vid(3)]})
        self.assertEqual(first["rows"][0][3:6], [1_000_500, 30, m.clock(NOW)])
        self.assertEqual(first["rows"][0][9], 10_000)
        self.assertEqual(first["rows"][0][11:13], [9123, 456])
        self.assertEqual(first["rows"][1][11:13], [0, None])
        self.assertIsNone(first["rows"][1][9])
        self.assertEqual(first["video_formats"][vid(1)], [30, "short"])
        self.assertEqual(other["rows"], original)
        self.assertEqual(other["video_formats"], {})
        self.assertEqual(len(shared_chart), 2)
        self.assertEqual(len(archive), 3)

    def test_legacy_channel_names_require_unambiguous_match(self):
        rows = [video(1), video(2), video(3)]
        rows[1][2] = rows[0][2]
        rows[2][14] = ""
        model = member(rows)
        model["marks"]["c"] = ["채널 1", "채널 3"]
        model["channel_map"] = {vid(3): cid(3)}
        self.assertEqual(m.watched_channels(model), {cid(3): "채널 3"})
        model["watch_ids"]["채널 1"] = cid(2)
        self.assertEqual(m.watched_channels(model), {cid(2): "채널 1", cid(3): "채널 3"})

    def test_creator_keeps_first_day_sample_without_inventing_one(self):
        published = datetime.fromtimestamp(NOW-120*H, m.KST).isoformat()
        channel = cid(1)
        result = None
        for hours in (120, 96, 20, 0):
            result = member([], NOW-hours*H)
            result["creator_channel"] = {"cid":channel, "title":"채널 1"}
            feed = {channel:{"stamp":m.clock(NOW-hours*H),
                             "videos":[[vid(1),"영상",120-hours,30,published,"short"]]}}
            m.append_uploads(result, {channel:"채널 1"}, feed, self.store)
        day = (m.clock(NOW-96*H), 24)
        self.assertIn(day, result["timeline"][vid(1)])
        self.assertEqual(m.with_first_day([], [day], published), [day])
        self.assertEqual(m.with_first_day([], [(m.clock(NOW),120)], published), [])

    def test_saved_uploads_deduplicate_and_only_merge_selected_channels(self):
        def feed(t, views):
            return {cid(i): {"stamp": m.clock(t), "videos": [
                [vid(i), "새 영상", views, 30, PUBLISHED, "short"]]} for i in (1, 2)}

        channels = {cid(1): "채널 1"}
        before = member([], NOW-24*H)
        m.append_uploads(before, channels, feed(NOW-24*H, 200), self.store)
        self.assertEqual([r[0] for r in before["rows"]], [vid(1)])
        self.assertEqual(before["growth24"], {})
        rows = [video(1, 500)]
        first, other = member(rows), member(rows)
        uploads = feed(NOW, 11_200)
        m.append_uploads(first, channels, uploads, self.store)
        m.append_uploads(first, channels, uploads, self.store)
        self.assertEqual(first["count"], 1)
        self.assertEqual(first["rows"][0][3], 11_200)
        self.assertEqual(first["rows"][0][11:13], [None,None])
        self.assertEqual(first["growth24"], {vid(1): [11_000, m.clock(NOW-24*H), m.clock(NOW)]})
        self.assertEqual(first["video_formats"], {vid(1): [30, "short"]})
        self.assertEqual(other["rows"], [video(1, 500)])
        self.assertEqual(other["timeline"], {})
        self.assertEqual(other["growth24"], {})
        self.assertNotIn(vid(2), first["timeline"])
        self.assertEqual(first["watched"], channels)


if __name__ == "__main__":
    unittest.main()
