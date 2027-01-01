"""Offline tests for public channel snapshots."""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import landing
from channel_stats import FORMAT_BATCHES, KST, _avatar, _formats, _video_format, update, update_catalog
from shortdata import load_catalog


def archive(i, legacy=False):
    return [f"{i:011d}", "공연", str(i), i + 300, 26, "2026-12-21 15:00:00",
            "2026-12-19 12:00:00", 0, "공연", 25000, "", 0, 0, "", "" if legacy else f"UC{i:022d}"]


def fake(key, endpoint, **options):
    if endpoint == "channels":
        return [dict(id=cid, snippet=dict(title="음악", publishedAt="2022-11-10T00:00:00Z",
                                          thumbnails={"medium": {"url": "https://yt3.ggpht.com/a"}}),
                     contentDetails={"relatedPlaylists": {"uploads": "UU" + cid[2:]}},
                     statistics=dict(hiddenSubscriberCount=True, viewCount="5723", videoCount="4"))
                for cid in options["id"].split(",")]
    if endpoint == "playlistItems":
        return [{"contentDetails": {"videoId": f"{int(options['playlistId'][2:]):09d}{i:02d}"}} for i in range(1,5)]
    if endpoint == "videos" and options["part"] == "snippet":
        return [dict(id=v, snippet={"channelId": f"UC{int(v):022d}"}) for v in options["id"].split(",")]
    if endpoint == "videos" and "player" in options["part"]:
        return [dict(id=v, snippet=dict(publishedAt="2026-12-10T00:01:02Z"),
                     player=dict(embedWidth="405", embedHeight="720"), contentDetails=dict(duration="PT26S"))
                for v in options["id"].split(",")]
    if endpoint == "videos":
        return [dict(id=v, snippet=dict(title="영상", channelId=f"UC{int(v[:9]):022d}",
                                         publishedAt=f"2026-11-{v[-2:]}T22:00:00Z"),
                     contentDetails=dict(duration="PT34S"), statistics=dict(viewCount="42" if v[-1]!="3" else ""),
                     status=dict(privacyStatus="public" if v[-1]!="4" else "private"))
                for v in options["id"].split(",")]
    raise AssertionError("unexpected endpoint")


class ChannelSnapshots(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "channel_stats.json"
        self.now = datetime(2026, 12, 21, 16, tzinfo=KST)

    @patch("channel_stats._fetch", side_effect=fake)
    def test_guest_summary_includes_monthly_history_and_detects_stale_data(self, fetch):
        base = self.path.with_name("shorts_history.csv")
        monthly = base.parent / "history" / "shorts_2027-01.csv"
        monthly.parent.mkdir()
        header = "timestamp,keyword,video_id,title,channel_title,view_count,duration_sec\n"
        base.write_text(header + "2026-12-31T00:00:00Z,private term,00000000001,공연,채널,100,25\n",
                        encoding="utf8")
        latest = header + "2027-01-01T00:00:00Z,private term,00000000001,공연,채널,500,25\n"
        monthly.write_text(latest, encoding="utf8")
        update_catalog("test-key", base, self.path)
        doc = json.loads(self.path.read_text(encoding="utf8"))
        summary = landing.snapshot(doc, base)
        self.assertEqual(summary, landing.overview(load_catalog(base)))
        self.assertEqual(summary["ranking"][0]["speed"], 400)
        self.assertNotIn("private term", str(doc))
        self.assertNotIn("test-key", str(doc))
        monthly.write_text(latest.replace("500", "600"), encoding="utf8")
        self.assertIsNone(landing.snapshot(doc, base))
        monthly.write_text(latest, encoding="utf8")
        self.assertEqual(landing.snapshot(doc, base), summary)
        extra = monthly.with_name("shorts_2027-02.csv")
        extra.write_text(header, encoding="utf8")
        self.assertIsNone(landing.snapshot(doc, base))
        extra.unlink()
        base.write_text(header, encoding="utf8")
        self.assertIsNone(landing.snapshot(doc, base))

    @patch("channel_stats._fetch", side_effect=fake)
    def test_concurrent_change_skips_guest_summary(self, fetch):
        with patch("channel_stats.load_catalog", return_value=[archive(1)]), \
                patch("landing.revision", side_effect=["earlier", "later"]):
            result = update_catalog("test-key", path=self.path)
        self.assertNotIn("landing", result)
        self.assertTrue(result["channels"])

    @patch("channel_stats._fetch", side_effect=fake)
    def test_safe_ordered_content_and_budget(self, fetch):
        rows = [archive(i, True) for i in range(80)]
        data = update(rows, "secret-value", self.path, self.now)
        self.assertEqual(fetch.call_count, 34 + 2)
        self.assertEqual(len(data["formats"]), 80)
        self.assertEqual(data["formats"][rows[0][0]], [26, "short", "2026-12-21"])
        self.assertEqual(len(data["channels"]), 16)
        self.assertEqual(len(data["map"]), 50)
        first = data["channels"][data["map"][rows[-1][0]]]
        self.assertEqual([r[4][8:10] for r in first["videos"]], ["02", "01"])
        self.assertEqual(first["videos"][0][2:4], [42, 34])
        self.assertEqual(first["stamp"], "2026-12-21 16:00:00")
        self.assertIsNone(first["subs"])
        self.assertEqual(first["views"], 5723)
        self.assertEqual(first["count"], 4)
        self.assertEqual(_avatar("https://yt3.ggpht.com.evil.example/a"), "")
        self.assertEqual(first["avatar"], "https://yt3.ggpht.com/a")
        self.assertNotIn("secret-value", self.path.read_text(encoding="utf8"))
        self.assertEqual(json.loads(self.path.read_text(encoding="utf8")), data)
        another = update(rows, "unused", self.path, self.now + timedelta(hours=1))
        self.assertEqual(len(another["channels"]), 32)

    def test_shorts_require_actual_duration_and_aspect(self):
        def video(length, width=405, height=720, date="2024-10-15", live="none", **extra):
            return _video_format(dict(contentDetails={"duration": length},
                                      snippet=dict(publishedAt=date+"T00:00:00Z", liveBroadcastContent=live),
                                      player=dict(embedWidth=width, embedHeight=height), **extra))
        self.assertEqual(video("PT0S"), (0, "unknown"))
        self.assertEqual(video("PT16S"), (16, "short"))
        self.assertEqual(video("PT3M", 720, 720), (180, "short"))
        self.assertEqual(video("PT3M1S"), (181, "regular"))
        self.assertEqual(video("PT30S", 720, 405), (30, "regular"))
        self.assertEqual(video("PT1M", date="2024-10-14"), (60, "short"))
        self.assertEqual(video("PT61S", date="2024-10-14"), (61, "regular"))
        self.assertEqual(video("PT30S", None, 0), (30, "unknown"))
        self.assertEqual(video("PT30S", live="live"), (30, "live"))
        self.assertEqual(video("P0D", live="upcoming"), (0, "live"))
        self.assertEqual(video("PT30S", liveStreamingDetails={"actualStartTime": "x"}), (30, "live"))

    @patch("channel_stats._fetch", side_effect=fake)
    def test_recheck_legacy_duration_with_bounded_calls(self, fetch):
        rows = [archive(i) for i in range(900)]
        rows[0][4] = 0
        rows[0][3] = 9_000_000
        rows[1][4] = 361
        result = _formats(rows, "unused", {}, self.now, float("inf"))
        self.assertEqual(fetch.call_count, FORMAT_BATCHES)
        self.assertEqual(len(result), FORMAT_BATCHES * 50)
        self.assertEqual(result[rows[0][0]][:2], [26, "short"])
        self.assertNotIn(rows[1][0], result)
        self.assertEqual(rows[0][4], 0)
        for call in fetch.call_args_list:
            self.assertEqual(call.kwargs["maxWidth"], call.kwargs["maxHeight"])
            self.assertLessEqual(len(call.kwargs["id"].split(",")), 50)
        fetch.side_effect = ValueError()
        self.assertEqual(_formats(rows, "unused", result, self.now, float("inf")), result)

    @patch("channel_stats._fetch", side_effect=fake)
    def test_reuse_failures_and_expiry(self, fetch):
        rows = [archive(1)]
        data = update(rows, "unused", self.path, self.now)
        fetch.reset_mock()
        self.assertEqual(update(rows, "unused", self.path, self.now + timedelta(hours=23)), data)
        fetch.assert_not_called()
        fetch.side_effect = ValueError()
        self.assertEqual(update(rows, "unused", self.path, self.now + timedelta(days=1)), data)
        self.assertEqual(update(rows, "unused", self.path, self.now + timedelta(days=29))["channels"], {})


if __name__ == "__main__":
    unittest.main()
