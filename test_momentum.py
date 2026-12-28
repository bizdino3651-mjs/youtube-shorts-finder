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
                 statistics=dict(viewCount="bad" if v == vid(4) else "1000500"),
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
        self.assertIsNone(snapshot[vid(2)][0]["subs"])
        self.assertNotIn(vid(3), snapshot)
        self.assertNotIn(vid(4), snapshot)
        restored = m.Pulse(self.store, "")
        self.assertEqual(restored.stamp, NOW)
        self.assertEqual(restored.snapshot[vid(1)][0]["views"], 1_000_500)
        restored._restore(NOW+33*H+1)
        self.assertEqual(restored.snapshot, {})
        self.assertEqual(restored.stamp, 0)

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
        self.assertEqual(first["growth24"], {vid(1): [11_000, m.clock(NOW-24*H), m.clock(NOW)]})
        self.assertEqual(first["video_formats"], {vid(1): [30, "short"]})
        self.assertEqual(other["rows"], [video(1, 500)])
        self.assertEqual(other["timeline"], {})
        self.assertEqual(other["growth24"], {})
        self.assertNotIn(vid(2), first["timeline"])
        self.assertEqual(first["watched"], channels)


if __name__ == "__main__":
    unittest.main()
