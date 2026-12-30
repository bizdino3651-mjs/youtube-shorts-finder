"""Offline checks for shared saved-channel uploads."""
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from watch_feed import CALLS_PER_HOUR, HOUR, MAX_QUEUE, WatchFeed


def channel(i):
    return f"UC{i:022d}"


def fake(key, endpoint, **params):
    if endpoint == "channels":
        return [dict(id=cid, contentDetails={"relatedPlaylists": {"uploads": "UU"+cid[2:]}})
                for cid in params["id"].split(",")]
    if endpoint == "playlistItems":
        n = int(params["playlistId"][2:])
        return [{"contentDetails": {"videoId": f"{n:09d}{i:02d}"}} for i in range(10)]
    if endpoint != "videos":
        raise AssertionError("unexpected request")
    result = []
    for vid in params["id"].split(","):
        n, i = int(vid[:9]), int(vid[9:])
        stamp = datetime.now(timezone.utc) - timedelta(days={1: 8, 2: -1}.get(i, 1), minutes=i)
        result.append(dict(id=vid, snippet=dict(title=f"영상 {i}", channelId=channel(n if i != 3 else n+1),
                                               publishedAt=stamp.strftime("%Y-%m-%dT%H:%M:%SZ")),
                           status=dict(privacyStatus={4: "private", 5: "unlisted"}.get(i, "public")),
                           statistics=dict(viewCount="0" if i == 0 else "101",
                                           likeCount="0" if i == 0 else "91",
                                           commentCount=None if i == 0 else "3"),
                           contentDetails=dict(duration="PT16S" if i != 6 else "P0D"),
                           player=dict(embedWidth="405" if i != 7 else "720", embedHeight="540"),
                           liveStreamingDetails={"actualStartTime": "x"} if i == 9 else None))
    return result


@patch("watch_feed._fetch", side_effect=fake)
@patch("watch_feed.Thread")
class WatchFeedChecks(unittest.TestCase):
    def test_cached_public_uploads_are_scoped(self, worker, fetch):
        feed = WatchFeed("test")
        a, b = channel(1), channel(2)
        self.assertEqual(WatchFeed("").read([a]), {})
        self.assertEqual(feed.read(["name", "", None]), {})
        worker.assert_not_called()
        self.assertEqual(feed.read([a, a, b]), {})
        self.assertEqual(feed.read([b]), {})
        worker.assert_called_once()
        fetch.assert_not_called()
        worker.call_args.kwargs["target"]()
        self.assertEqual(fetch.call_count, 4)
        self.assertEqual(set(feed.read([b])), {b})
        snapshot = feed.read([a])[a]
        datetime.strptime(snapshot["stamp"], "%Y-%m-%d %H:%M:%S")
        self.assertEqual([r[1] for r in snapshot["videos"]], ["영상 0", "영상 7", "영상 8", "영상 9"])
        self.assertEqual([r[5] for r in snapshot["videos"]], ["short", "regular", "short", "live"])
        self.assertEqual(snapshot["videos"][0][2:4], [0, 16])
        self.assertEqual(snapshot["videos"][0][6:], [0, None])
        self.assertEqual(snapshot["videos"][1][6:], [91, 3])
        snapshot["videos"][0][1] = "modified"
        self.assertEqual(feed.read([a])[a]["videos"][0][1], "영상 0")
        worker.assert_called_once()

    def test_retries_reuse_cache(self, worker, fetch):
        feed, ids = WatchFeed("test"), [channel(1)]
        with patch("watch_feed.time.monotonic", return_value=1):
            feed.read(ids)
            feed._run()
            data = feed.read(ids)
        fetch.side_effect = ValueError("quota")
        with patch("watch_feed.time.monotonic", return_value=HOUR + 10):
            self.assertEqual(feed.read(ids), data)
            feed._run()
            self.assertEqual(feed.read(ids), data)
        self.assertEqual(worker.call_count, 2)
        self.assertFalse(feed._running)

    def test_queue_and_hourly_limit(self, worker, fetch):
        feed = WatchFeed("test")
        for i in range(10):
            feed.read([channel(i*20+j) for j in range(20)])
        self.assertEqual(len(feed._queue), MAX_QUEUE)
        feed._run()
        self.assertLessEqual(fetch.call_count, CALLS_PER_HOUR)
        self.assertTrue(feed._queue)
        feed.read([channel(50)])
        worker.assert_called_once()
        self.assertTrue(all(len(c.kwargs["id"].split(",")) <= 50
                            for c in fetch.call_args_list if c.args[1] == "videos"))


if __name__ == "__main__":
    unittest.main()
