"""Offline tests for public channel snapshots."""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from channel_stats import KST, _avatar, update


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
    def test_safe_ordered_content_and_budget(self, fetch):
        rows = [archive(i, True) for i in range(80)]
        data = update(rows, "secret-value", self.path, self.now)
        self.assertEqual(fetch.call_count, 34)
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
