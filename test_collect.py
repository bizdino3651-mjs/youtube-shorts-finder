import csv
import json
import os
import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
import collect
import shortdata

NOW = datetime(2026, 12, 21, 12, 10, 0, tzinfo=timezone.utc)


def api(key, endpoint, **p):
    if endpoint == "search":
        return [{"id": {"videoId": "newclip1234"}}, {"id": {"videoId": "toolong1234"}}]
    ids = p["id"].split(",")
    assert len(ids) <= 50
    if endpoint == "videos":
        return [{"id": v, "statistics": {"viewCount": "250", "likeCount": "10", "commentCount": "3"},
                 "snippet": {"title": "제목", "channelTitle": "채널", "channelId": "C"+v,
                             "publishedAt": "2026-12-19T01:02:03Z"},
                 "contentDetails": {"duration": "PT3M1S" if v == "toolong1234" else "PT1M12S"}}
                for v in ids]
    return [{"id": c, "statistics": {"subscriberCount": "23"}, "snippet": {"country": "KR"}} for c in ids]


class Collector(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, SHORTPA_SHOP_SOURCES=""))
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "history.csv"
        self.old = ["2026-12-20 23:30:00", "키워드", "testclip123", "제목,줄\n바꿈", "채널", "50", "60"]
        self.write([self.old])

    def write(self, rows):
        with self.path.open("w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([collect.BASE, *rows])

    def rows(self):
        with self.path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.reader(f))

    def collect(self):
        return collect.collect_shorts(self.path, NOW, "test")

    @patch("collect._fetch", side_effect=api)
    def test_sources_opt_in_fail_closed(self, fetch):
        pair = ["테스트", "00000000000"]
        for raw in ("", "bad", "{}", "[1]", '[["","00000000000"]]', '[["테스트","bad"]]',
                    json.dumps([pair, pair]), json.dumps([["가", f"{i:011}"] for i in range(31)])):
            os.environ["SHORTPA_SHOP_SOURCES"] = raw
            self.assertEqual(collect._shop_sources(), {})
        self.assertEqual(self.collect(), 2)
        self.assertEqual([c.args[1] for c in fetch.call_args_list], ["search", "search", "videos", "channels"])

    def test_rotate_by_completed_rounds_and_bound_requests(self):
        pairs = [[f"샘플 {i}", f"{i:011}"] for i in range(30)]
        os.environ["SHORTPA_SHOP_SOURCES"] = json.dumps(pairs)
        scanned = []

        def rotate(key, endpoint, **p):
            if endpoint == "videos" and p["part"] == "snippet,status":
                return [{"id": vid, "snippet": {"channelId": "UC"+vid*2, "channelTitle": f"샘플{int(vid)}"},
                         "status": {"privacyStatus": "public"}} for vid in reversed(p["id"].split(","))]
            if endpoint == "channels" and p["part"] == "contentDetails":
                return [{"id": c, "contentDetails": {"relatedPlaylists": {"uploads": "UU"+c[2:]}}}
                        for c in p["id"].split(",")]
            if endpoint == "playlistItems":
                self.assertEqual(p["maxResults"], 5)
                scanned.append(p["playlistId"])
                return []
            return api(key, endpoint, **p)

        with patch("collect._fetch", side_effect=rotate):
            for n in range(10):
                now = NOW.replace(day=21+n//2, hour=(n%2)*12)
                collect.collect_shorts(self.path, now, "test")
                self.assertEqual(len(scanned), 3*(n+1))
        self.assertEqual(set(scanned), {"UU"+vid*2 for _, vid in pairs})

    def test_public_shorts_from_verified_owners_only(self):
        os.environ["SHORTPA_SHOP_SOURCES"] = json.dumps([["확인", "seedclip001"], ["불일치", "seedclip002"]])
        cid = "UC" + "1"*22

        def feed(key, endpoint, **p):
            if endpoint == "videos" and p["part"] == "snippet,status":
                return [{"id": vid, "snippet": {"channelId": owner, "channelTitle": "확인"},
                         "status": {"privacyStatus": "public"}}
                        for vid, owner in [("seedclip001", cid), ("seedclip002", "UC"+"2"*22)]]
            if endpoint == "channels" and p["part"] == "contentDetails":
                self.assertEqual(p["id"], cid)
                return [{"id": cid, "contentDetails": {"relatedPlaylists": {"uploads": "UU"+"1"*22}}}]
            if endpoint == "playlistItems":
                return [{"contentDetails": {"videoId": v}} for v in
                        ("newclip1234", "wrongCID123", "private1234", "regular1234", "outdate1234")]
            results = api(key, endpoint, **p)
            if endpoint == "videos":
                for item in results:
                    vid = item["id"]
                    item["status"] = {"privacyStatus": "private" if vid == "private1234" else "public"}
                    item["player"] = {"embedWidth": 400, "embedHeight": 300 if vid == "regular1234" else 720}
                    if vid not in ("wrongCID123", "testclip123"):
                        item["snippet"]["channelId"] = cid
                    if vid == "outdate1234":
                        item["snippet"]["publishedAt"] = "2026-11-19T01:02:03Z"
            return results

        with patch("collect._fetch", side_effect=feed):
            self.assertEqual(self.collect(), 2)
        self.assertEqual([r[1:3] for r in self.rows()[2:]],
                         [[collect.SHOP_TAG, "newclip1234"], ["키워드", "testclip123"]])

    def test_seed_outage_preserves_regular_collection(self):
        os.environ["SHORTPA_SHOP_SOURCES"] = '[["테스트", "seedclip001"]]'

        def unavailable(key, endpoint, **p):
            if p["part"] == "snippet,status":
                raise ValueError("quota")
            return api(key, endpoint, **p)
        with patch("collect._fetch", side_effect=unavailable):
            self.assertEqual(self.collect(), 2)
        self.assertNotIn(collect.SHOP_TAG, [r[1] for r in self.rows()])

    def test_playlist_finds_new_short_despite_partial_outage(self):
        os.environ["SHORTPA_SHOP_SOURCES"] = '[["가", "seedclip001"], ["나", "seedclip002"]]'
        first, second = "UC"+"1"*22, "UC"+"2"*22

        def feed(key, endpoint, **p):
            if endpoint == "search":
                raise ValueError("quota")
            if endpoint == "videos" and p["part"] == "snippet,status":
                return [{"id": vid, "snippet": {"channelId": owner, "channelTitle": name},
                         "status": {"privacyStatus": "public"}}
                        for vid, owner, name in [("seedclip001", first, "가"), ("seedclip002", second, "나")]]
            if endpoint == "channels" and p["part"] == "contentDetails":
                return [{"id": c, "contentDetails": {"relatedPlaylists": {"uploads": "UU"+c[2:]}}}
                        for c in (first, second)]
            if endpoint == "playlistItems":
                if p["playlistId"].endswith("1"):
                    raise ValueError("missing")
                return [{"contentDetails": {"videoId": "upload00001"}}] * 2
            results = api(key, endpoint, **p)
            if endpoint == "videos":
                for item in results:
                    if item["id"] == "upload00001":
                        item["snippet"].update(channelId=second, channelTitle="나")
                        item["player"] = {"embedWidth": 400, "embedHeight": 720}
                        item["status"] = {"privacyStatus": "public"}
            return results

        with patch("collect._fetch", side_effect=feed):
            self.assertEqual(self.collect(), 2)
        self.assertEqual(collect.history(self.path)["upload00001"][1], collect.SHOP_TAG)

    def test_due_shopping_slots_preserve_stable_core(self):
        rows = {i: ("", collect.SHOP_TAG if i < 8 else "", i) for i in range(40)}
        watch = collect._watchlist(rows, set(range(28)), set(rows))
        self.assertEqual(len(watch), 20)
        self.assertTrue(set(range(28, 40)).issubset(watch))
        self.assertEqual(len(set(watch) & set(range(8))), 4)

    @patch("collect._fetch", side_effect=api)
    def test_migrate(self, fetch):
        self.assertEqual(self.collect(), 2)
        data = self.rows()
        self.assertEqual(data[0], list(collect.HEADER))
        self.assertEqual(data[1], self.old + [""]*6)
        self.assertEqual(data[2][6:], ["72","2026-12-19T01:02:03Z","23","10","3","KR","Cnewclip1234"])
        self.assertNotIn("toolong1234", [r[2] for r in data])
        result = {r[0]:r for r in shortdata.load(self.path)}
        self.assertEqual(result["testclip123"][5:8], ["2026-12-21 21:10:00", "2026-12-21 08:30:00", 50])
        self.assertEqual(self.collect(), 0)
        self.assertEqual(sum(c.args[1]=="search" for c in fetch.call_args_list), 2)
        self.assertEqual(self.rows(), data)

    def test_partial(self):
        def degraded(key, endpoint, **p):
            if endpoint in ("search", "channels"):
                raise ValueError("quota")
            return api(key, endpoint, **p)
        with patch("collect._fetch", side_effect=degraded):
            self.assertEqual(self.collect(), 1)
        self.assertEqual(self.rows()[-1][5:9], ["250","72","2026-12-19T01:02:03Z",""])

    @patch("collect._fetch", side_effect=ValueError("quota"))
    def test_no_data(self, fetch):
        orig = self.path.read_bytes()
        with self.assertRaises(RuntimeError):
            self.collect()
        self.assertEqual(orig, self.path.read_bytes())

    @patch("collect._fetch", side_effect=api)
    def test_batch(self, fetch):
        self.write([[*self.old[:2],f"{i:011}",*self.old[3:]] for i in range(260)])
        self.assertEqual(self.collect(), 80)
        self.assertEqual(len(self.rows()), 341)
        self.assertEqual(sum(c.args[1]=="channels" for c in fetch.call_args_list), 2)

    @patch("collect._fetch", side_effect=api)
    def test_priority_day_rechecks_preserve_batch_budget_and_archive(self, fetch):
        root = self.path.parent
        self.path = root / "shorts_history.csv"
        vids = [f"{i:011}" for i in range(300)]
        # Last eight were sampled one day ago but also have a newer observation.
        # Confirmed Shorts and not-yet-checked candidates both need measurements.
        due = vids[-8:]
        rows = [["2026-12-31 02:10:00", "", v, "쇼츠", "채널", 10, 30] for v in due]
        rows += [["2026-12-31 22:10:00", "", v, "쇼츠", "채널", 100+i, 30] for i, v in enumerate(vids)]
        self.write(rows)
        archive = self.path.read_bytes()
        formats = {v: [30, "short", "2026-12-31"] for v in vids[:12]}
        formats[vids[42]] = [30, "regular", "2026-12-31"]
        (root / "channel_stats.json").write_text(json.dumps({"formats": formats}))
        now = datetime(2027, 1, 1, 2, 12, tzinfo=timezone.utc)
        with patch("collect.tracked", return_value=vids[30:130]):
            self.assertEqual(collect.collect_archive(root, now, "unused"), 100)
        self.assertEqual(self.path.read_bytes(), archive)
        fresh = collect.history(root / "history" / "shorts_2027-01.csv")
        self.assertTrue(set(vids[:12]+due).issubset(fresh))
        self.assertEqual(sum(c.args[1]=="search" for c in fetch.call_args_list), 2)
        self.assertLessEqual(sum(c.args[1]=="videos" for c in fetch.call_args_list), 3)
        self.assertEqual(sum(c.args[1]=="channels" for c in fetch.call_args_list), 2)
        growth = {}
        shortdata.load_catalog(self.path, growth=growth)
        self.assertEqual(set(growth), set(due))
        self.assertEqual(growth[due[0]], [240, "2026-12-31 11:10:00", "2027-01-01 11:12:00"])

    @patch("collect._fetch", side_effect=api)
    def test_write_error(self, fetch):
        orig = self.path.read_bytes()
        with patch("collect.os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.collect()
        self.assertEqual(orig, self.path.read_bytes())

    @patch("collect._fetch", side_effect=api)
    def test_malformed(self, fetch):
        self.write([self.old, ["bad"]])
        orig = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.collect()
        self.assertEqual(orig, self.path.read_bytes())
        fetch.assert_not_called()

    @patch("collect._fetch", side_effect=api)
    def test_month_boundary(self, fetch):
        root = self.path.parent
        self.path = root / "shorts_history.csv"
        self.write([self.old])
        dec = datetime.fromisoformat("2027-01-01T08:59:59+09:00")
        jan = datetime.fromisoformat("2027-01-01T09:00:00+09:00")
        collect.collect_archive(root, dec, "test")
        self.assertFalse((root / "history").exists())
        baseline = self.path.read_bytes()
        collect.collect_archive(root, jan, "test")
        self.assertEqual(self.path.read_bytes(), baseline)
        shard = root / "history" / "shorts_2027-01.csv"
        self.assertEqual(collect.history(shard)["testclip123"][0], "2027-01-01 00:00:00")
        self.assertEqual(collect.collect_archive(root, jan, "test"), 0)
        collect.collect_archive(root, jan.replace(hour=10), "test")
        with shard.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], list(collect.HEADER))
        self.assertEqual(len([r for r in rows if r[2]=="testclip123"]), 2)
        self.assertEqual(self.path.read_bytes(), baseline)

    def test_refresh_previous_shards(self):
        root = self.path.parent
        folder = root / "history"
        folder.mkdir()
        expected = {}
        for month in (1, 2):
            self.path = folder / f"shorts_2027-{month:02d}.csv"
            self.write([[f"2027-{month:02d}-02 00:11:11", "키워드", f"{month:011}", *self.old[3:]]])
            expected[self.path] = self.path.read_bytes()
        def refresh_only(key, endpoint, **p):
            if endpoint == "search":
                raise ValueError("quota")
            return api(key, endpoint, **p)
        with patch("collect._fetch", side_effect=refresh_only):
            now = datetime(2027, 3, 1, tzinfo=timezone.utc)
            self.assertEqual(collect.collect_archive(root, now, "test"), 2)
        for month_path, original in expected.items():
            self.assertEqual(month_path.read_bytes(), original)
        self.assertEqual(set(collect.history(folder / "shorts_2027-03.csv")), {"00000000001","00000000002"})
