import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier, Event
from unittest.mock import Mock, patch

from membership import Store
from search_store import SearchStore, _pacific_day


def utc(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())


def video(query, *args, views=100):
    stamp = "2027-05-01 15:00:00"
    return [["0123456789A", "영상", "채널", views, 40, stamp, stamp, views, query,
             None, "2027-05-01T00:00:00Z", 1, 0, "KR", "UC123"]]


class SearchStoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Store(Path(temp.name) / "search.db")
        self.start = utc("2027-05-01 06:00:00")
        patcher = patch("search_store.time.time", return_value=self.start)
        self.clock = patcher.start()
        self.addCleanup(patcher.stop)
        self.search = SearchStore(self.db)

    def request(self, query, fetch=video, user="member_private", **kw):
        opts = dict(order="date", days=7, longform=False, region="KR")
        opts.update(kw)
        return self.search.request(user, query, fetch=fetch, **opts)

    def test_drama_public_query_is_separate_from_member_data(self):
        fetch = Mock(side_effect=video)
        self.request("내 검색어")
        self.assertFalse(self.search.drama_results()["rows"])
        self.search.refresh_drama(fetch)
        public = self.search.drama_results()
        self.assertEqual(public["rows"], video(""))
        self.assertEqual(public["stamp"], self.start)
        self.assertEqual(self.search.stats()["popular"], 0)
        self.assertEqual(self.search.stats()["remaining"], 35)
        self.clock.return_value = self.start + 86399
        self.search.refresh_drama(fetch)
        self.assertEqual(fetch.call_count, 1)
        self.clock.return_value = self.start + 86400
        self.search.refresh_drama(fetch)
        self.assertEqual(fetch.call_count, 2)
        self.clock.return_value += 28 * 86400
        self.assertFalse(self.search.drama_results()["rows"])

    def test_cache_is_shared_but_keywords_are_private(self):
        original = "  CaFe\u0301  \t 고양이 "
        query = "café 고양이"
        first = self.request(original)
        self.assertEqual((first["source"], first["stamp"]), ("youtube", self.start))
        self.assertEqual(first["rows"][0][8], original)
        first["rows"][0][1] = "mutated"
        self.search = SearchStore(self.db)
        hit = self.request(query, None, user="other")
        self.assertEqual(hit["source"], "cache")
        self.assertEqual(hit["rows"], video(query))
        self.assertEqual(self.search.recent(), video(""))
        with self.db._db() as db:
            for table in ("search_videos", "search_cache", "search_votes", "search_calls"):
                values = [tuple(r) for r in db.execute("SELECT * FROM " + table)]
                self.assertNotIn("member_private", str(values))
                self.assertNotIn("CaFe", str(values))
        self.assertEqual(self.search.stats(), dict(videos=1, popular=0, remaining=35))

    def test_filters_empty_results_and_video_upsert(self):
        fetch = Mock(return_value=[])
        self.assertEqual(self.request("영화", fetch)["source"], "youtube")
        self.assertEqual(self.request("영화", fetch)["source"], "cache")
        self.assertEqual(fetch.call_count, 1)
        for opts in (dict(days=30), dict(longform=True), dict(order="relevance"), dict(region="US")):
            self.assertEqual(self.request("영화", **opts)["source"], "youtube")
        self.clock.return_value += 10
        self.request("다른검색", lambda *a: video(*a, views=900))
        self.assertEqual(self.search.recent(), video("", views=900))
        self.assertEqual(self.search.recent(0), [])
        self.assertEqual(self.search.stats()["remaining"], 30)

    def test_stale_then_physical_expiry(self):
        error = Mock(side_effect=RuntimeError("private error"))
        self.request("정리")
        self.clock.return_value += 6 * 3600 - 1
        self.assertEqual(self.request("정리", error)["source"], "cache")
        self.assertFalse(error.called)
        self.clock.return_value += 1
        for fetch in (error, None, lambda *args: [["bad"]]):
            self.assertEqual(self.request("정리", fetch),
                             dict(rows=video("정리"), stamp=self.start, source="stale"))
        self.assertEqual(self.request("새단어", error), dict(rows=[], stamp=0, source="catalog"))
        self.clock.return_value = self.start + 28 * 86400
        self.assertEqual(self.search.recent(), [])
        with self.db._db() as db:
            for table in ("search_videos", "search_cache", "search_votes", "search_calls"):
                self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
        self.assertEqual(self.request("정리", None)["source"], "catalog")

    def test_read_only_renders_and_exact_cleanup_deadlines(self):
        self.request("첫째")
        self.clock.return_value += 4
        self.request("둘째")
        with patch.object(self.db, "_db", wraps=self.db._db) as connections:
            for _ in range(3):
                self.search.stats()
                self.search.recent()
            self.assertEqual(connections.call_count, 6)
            self.assertTrue(all(not call.args and not call.kwargs for call in connections.call_args_list))
        # The video was updated four seconds after the first cache entry.
        self.clock.return_value = self.start + 28 * 86400
        self.assertEqual(self.search.stats()["videos"], 1)
        with self.db._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM search_cache").fetchone()[0], 1)
        self.clock.return_value += 4
        self.assertEqual(self.search.recent(), [])
        self.assertEqual(self.search.stats()["videos"], 0)

    def test_popular_unique_accounts_filters_and_cooldown(self):
        for user in ("one", "ONE", "one", "two"):
            self.request("  유행어   A", None, user, region="US")
        self.clock.return_value += 86400
        self.request("유행어 a", None, "one", region="US")
        self.assertEqual(self.search.stats()["popular"], 0)
        self.request("유행어 a", None, "three", region="KR")
        fetch = Mock(side_effect=video)
        self.assertEqual(self.search.stats()["popular"], 1)
        refreshed = self.search.refresh_one(fetch)
        self.assertEqual(refreshed["source"], "youtube")
        self.assertEqual(refreshed["rows"], video(""))
        fetch.assert_called_once_with("유행어 a", "date", 7, False, "US")
        self.assertIsNone(self.search.refresh_one(fetch))
        self.clock.return_value += 86400 - 1
        self.assertIsNone(self.search.refresh_one(fetch))
        self.clock.return_value += 1
        self.assertEqual(self.search.refresh_one(fetch)["source"], "youtube")
        self.assertEqual(self.search.stats()["remaining"], 36)
        self.clock.return_value = self.start + 7 * 86400
        self.assertEqual(self.search.stats()["popular"], 0)

    def test_sensitive_terms_excluded(self):
        for query in ("user@example.com", "ID＠example.com", "010-0000-0000", "02 123 4567",
                      "https://example.org/a", "abc.co.kr", "@handle", "＋８２ １０ ００００ ００００"):
            for user in ("one", "two", "three"):
                self.request(query, None, user)
        self.assertEqual(self.search.stats()["popular"], 0)
        self.assertIsNone(self.search.refresh_one(video))
        with self.db._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM search_votes").fetchone()[0], 0)

    def test_member_budget_failure_charged_and_pacific_reset(self):
        # Create yesterday's cache, then use all of today's member calls before midnight.
        self.clock.return_value -= 86400
        self.request("old")
        self.clock.return_value = self.start
        fetch = Mock(side_effect=ValueError("fail"))
        for i in range(36):
            self.request("실패" + str(i), fetch)
        self.assertEqual(self.search.stats()["remaining"], 0)
        self.assertEqual(self.request("old", fetch)["source"], "stale")
        self.assertEqual(self.request("more", fetch)["source"], "limited")
        self.assertEqual(fetch.call_count, 36)
        self.clock.return_value += 3600
        self.assertEqual(self.search.stats()["remaining"], 36)
        self.assertEqual(self.request("more")["source"], "youtube")

    def test_background_budget_ranking_and_user_search_cooldown(self):
        for i in range(10):
            for user in ("one", "two", "three"):
                self.request("topic" + str(i), None, user)
        self.request("topic9", None, "four")
        self.request("topic0", video)
        fetch = Mock(side_effect=video)
        for _ in range(8):
            self.assertEqual(self.search.refresh_one(fetch)["source"], "youtube")
        self.assertIsNone(self.search.refresh_one(fetch))
        self.assertEqual(fetch.call_count, 8)
        topics = [call.args[0] for call in fetch.call_args_list]
        self.assertEqual(topics[0], "topic9")
        self.assertNotIn("topic0", topics)
        self.assertEqual(len(set(topics)), 8)
        self.assertEqual(self.search.stats()["remaining"], 35)

    def test_single_flight_between_sessions_and_no_lock_during_fetch(self):
        arrived, release = Event(), Event()

        def slow(*args):
            arrived.set()
            release.wait(5)
            return video(*args)

        fetch = Mock(side_effect=slow)
        with ThreadPoolExecutor(max_workers=5) as pool:
            first = pool.submit(self.request, "Film", fetch)
            self.assertTrue(arrived.wait(2))
            try:
                other = SearchStore(self.db)
                rest = [pool.submit(other.request, str(i), "FILM", "date", 7, False, "KR", fetch)
                        for i in range(4)]
                self.assertEqual(other.stats()["remaining"], 35)
            finally:
                release.set()
            self.assertEqual(first.result()["source"], "youtube")
            for follower in rest:
                self.assertEqual(follower.result(), dict(rows=video("FILM"), source="cache", stamp=self.start))
        self.assertEqual(fetch.call_count, 1)

    def test_distinct_inflight_calls_bounded(self):
        ready, release = Barrier(5), Event()

        def slow(*args):
            ready.wait(timeout=4)
            release.wait(5)
            return []

        with ThreadPoolExecutor(max_workers=4) as pool:
            calls = [pool.submit(self.request, str(i), slow) for i in range(4)]
            try:
                ready.wait(timeout=4)
                self.assertEqual(self.request("next")["source"], "limited")
            finally:
                release.set()
            self.assertTrue(all(call.result()["source"] == "youtube" for call in calls))

    def test_pacific_fallback(self):
        with patch("search_store._PACIFIC", None):
            for month, hour in ((1, 8), (7, 7), (12, 8)):
                day = "2027-%02d-" % month
                midnight = utc(day + "02 %02d:00:00" % hour)
                self.assertEqual(_pacific_day(midnight - 1), day + "01")
                self.assertEqual(_pacific_day(midnight), day + "02")


if __name__ == "__main__":
    unittest.main()
