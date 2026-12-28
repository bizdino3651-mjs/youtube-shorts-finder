import csv
import json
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
