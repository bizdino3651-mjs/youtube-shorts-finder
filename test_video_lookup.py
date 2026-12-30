"""No network or API credentials required."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import video_lookup as lookup
from membership import Store

ID = "a0000000000"
CID = "UC" + "y"*22
NOW = datetime.fromisoformat("2026-12-29T15:10:00Z").timestamp()


def video(vid=ID, cid=CID, *, views="100", privacy="public", day=1):
    return dict(id=vid, status=dict(privacyStatus=privacy),
                snippet=dict(title="신제품", channelId=cid, channelTitle="채널",
                             publishedAt=f"2026-12-{day:02d}T07:00:00Z"),
                player=dict(embedWidth=405, embedHeight=720),
                contentDetails=dict(duration="PT45S"),
                statistics=dict(viewCount=views, likeCount="0"))


def listing(ids):
    return [dict(contentDetails=dict(videoId=i)) for i in ids]


class VideoLookupTest(unittest.TestCase):
    def setUp(self):
        self.start(patch.object(lookup, "_used", 0))
        self.start(patch.object(lookup, "_day", ""))
        self.clock = self.start(patch("video_lookup.time.time", return_value=NOW))
        self.fetch = self.start(patch("video_lookup._fetch"))
        self.api = lookup.VideoLookup("mock")

    def start(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def test_bad_input_never_reaches_youtube(self):
        for v in (None, "", 1, ID+" ", ID+"\n", "https://youtube.com/shorts/"+ID, "a"*10+"?"):
            with self.assertRaises(ValueError):
                self.api.read(v)
        with self.assertRaisesRegex(ValueError, "API"):
            lookup.VideoLookup(" ").read(ID)
        self.fetch.assert_not_called()

    def test_five_minute_ticks_hourly_peers_and_restarting_the_cache(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = Store(Path(temp.name) / "test.sqlite")
        api = lookup.VideoLookup("mock", store=db)
        other = "b0000000000"
        self.fetch.side_effect = [[video()], listing([other]), [video(other)],
                                  [video(views="148")], [video(views="1000")], [],
                                  [video(views="1300")], [], [video(privacy="private")]]
        self.assertEqual(len(api.read(ID)["peers"]), 1)
        self.clock.return_value += 299
        self.assertEqual(api.read(ID)["row"][3], 100)
        self.clock.return_value += 1
        report = api.read(ID)
        self.assertEqual(len(report["peers"]), 1)
        self.assertEqual(self.fetch.call_count, 4)
        self.assertEqual([p[1] for p in report["recent"]], [100, 148])
        self.clock.return_value = NOW + 3600
        self.assertFalse(api.read(ID)["peers"])
        self.clock.return_value += 300
        reboot = lookup.VideoLookup("mock", store=db)
        self.assertEqual([p[1] for p in reboot.read(ID)["timeline"]], [100,148,1000,1300])
        self.clock.return_value += 300
        with patch("video_lookup.DAILY_CALLS", 8), self.assertRaisesRegex(ValueError, "한도"):
            reboot.read(ID)
        with self.assertRaisesRegex(ValueError, "공개 쇼츠"):
            reboot.read(ID)
        with db._db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM public_short_ticks").fetchone()[0], 0)

    def test_only_public_verified_short_with_counter(self):
        regular = video()
        regular["player"] = {"embedWidth": 720, "embedHeight": 405}
        for invalid in (video(privacy="private"), video(privacy="unlisted"), regular,
                        video(views=None), video("b0000000000"), dict(video(), status={}),
                        dict(video(), liveStreamingDetails={"actualStartTime":"2026-01-01"})):
            self.fetch.return_value = [invalid]
            with self.assertRaisesRegex(ValueError, "공개 쇼츠"):
                self.api.read(ID)
        self.assertTrue(all(call.args[1] == "videos" for call in self.fetch.call_args_list))

    def test_public_peers_order_format_and_ownership(self):
        ids = [f"b{i:010d}" for i in range(23)]
        peers = [video(v, day=i+1) for i,v in enumerate(ids)]
        peers[1]["status"]["privacyStatus"] = "unlisted"
        peers[2]["snippet"]["channelId"] = "UC" + "p"*22
        peers[3]["player"] = {}
        self.fetch.side_effect = [[video(views="0")], listing([ID,*ids]), peers]
        result = self.api.read(ID)
        self.assertEqual(result["row"], [ID,"신제품","채널",0,45,"2026-12-30 00:10:00",
                         "2026-12-30 00:10:00",0,"",None,"2026-12-01T07:00:00Z",0,None,"",CID])
        self.assertEqual(result["fmt"], [45,"short"])
        self.assertEqual(result["timeline"], [["2026-12-30 00:10:00",0]])
        self.assertEqual([r[0][0] for r in result["peers"]], ids[19:3:-1]+ids[:1])
        self.assertEqual([c.args[1] for c in self.fetch.call_args_list], ["videos","playlistItems","videos"])
        self.assertEqual(self.fetch.call_args_list[1].kwargs["playlistId"], "UU"+CID[2:])
        self.assertEqual(self.fetch.call_args_list[2].kwargs["id"].split(","), ids[:20])

    def test_shared_cache_isolation_expiry_and_corrected_views(self):
        self.fetch.side_effect = [[video()], [], [video(views="80")], [], [video(privacy="private")]]
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(self.api.read, [ID]*10))
        self.assertEqual(self.fetch.call_count, 2)
        results[0]["row"][3] = -1
        results[1]["timeline"][0][1] = -1
        self.clock.return_value += 599
        self.assertEqual(self.api.read(ID)["row"][3], 100)
        self.clock.return_value += 1
        result = self.api.read(ID)
        self.assertEqual(result["timeline"], [["2026-12-30 00:10:00",100],["2026-12-30 00:20:00",80]])
        self.assertEqual(result["row"][6:8], result["timeline"][0])
        self.clock.return_value += 600
        with self.assertRaises(ValueError):
            self.api.read(ID)
        self.assertNotIn(ID, self.api._cache)

    @patch("video_lookup.DAILY_CALLS", 2)
    def test_shared_budget_counts_failures_and_resets(self):
        self.fetch.side_effect = [RuntimeError("private-key"), [video()], [video()], []]
        with self.assertRaises(ValueError) as error:
            self.api.read(ID)
        self.assertNotIn("private-key", str(error.exception))
        self.assertEqual(self.api.read(ID)["peers"], [])
        with self.assertRaisesRegex(ValueError, "한도"):
            lookup.VideoLookup("another").read(ID)
        self.assertEqual(self.api.read(ID)["row"][0], ID)
        self.assertEqual(self.fetch.call_count, 2)
        self.clock.return_value += 86400
        self.assertEqual(len(self.api.read(ID)["timeline"]), 2)
        self.assertEqual(self.fetch.call_count, 4)

    @patch("video_lookup.MAX_VIDEOS", 1)
    def test_peer_failures_do_not_erase_target_or_exceed_cache_bound(self):
        other = "b0000000000"
        self.fetch.side_effect = [[video()], ValueError("playlist"), [video(other)],
                                  listing([ID]), ValueError("batch")]
        self.assertEqual(self.api.read(ID)["peers"], [])
        self.assertEqual(self.api.read(other)["peers"], [])
        self.assertEqual(list(self.api._cache), [other])


if __name__ == "__main__":
    unittest.main()
