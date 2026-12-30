import csv
from datetime import datetime, timedelta
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
import shortdata as d


class TestData(unittest.TestCase):
    def test_long_periods_use_nearest_real_counts_even_across_files(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "shorts_history.csv"
            hist = Path(folder) / "history"
            hist.mkdir()
            end = datetime(2027,1,17,0)
            def write(path, days):
                with path.open("w", encoding="utf8", newline="") as out:
                    writer = csv.writer(out)
                    writer.writerow("timestamp,keyword,video_id,title,channel_title,view_count,duration_sec".split(","))
                    for day in days:
                        writer.writerow([end-timedelta(days=day),"","abcdefghijk","영상","채널",10000-day**2,33])
            write(base,range(17,44))
            write(hist/"shorts_2027-01.csv",range(17))
            timeline, windows = {}, {}
            rows = d.load_catalog(base, timeline=timeline, window_growth=windows)
            self.assertEqual(len(rows),1)
            chart = timeline["abcdefghijk"]
            self.assertLessEqual(len(chart),30)
            for days in (7,30):
                change,start,finish = windows[f"{days}d"]["abcdefghijk"]
                self.assertEqual(change, days**2)
                self.assertEqual(dict(chart)[finish]-dict(chart)[start], change)

    def test_long_periods_ignore_gaps_and_keep_counter_corrections(self):
        end=datetime(2026,12,30,12)
        for days,hours in ((7,6),(30,12)):
            mark=end-timedelta(days=days,hours=hours)
            bad=[(str(mark-timedelta(seconds=1)),5000),(str(end),100)]
            self.assertIsNone(d._window_change(bad, days))
            ok=[(str(mark),110),(str(end),100)]
            self.assertEqual(d._window_change(ok,days),[-10,str(mark),str(end)])
            ok.insert(1,(str(end-timedelta(days=days)),98))
            self.assertEqual(d._window_change(ok,days)[0],2)

    def test_day_growth_uses_nearest_measurement_before_chart_sampling(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shorts_history.csv"
            start = datetime(2026, 12, 25, 2)
            with path.open("w", encoding="utf8", newline="") as out:
                writer = csv.writer(out)
                writer.writerow("timestamp,keyword,video_id,title,channel_title,view_count,duration_sec".split(","))
                for hour in reversed(range(49)):
                    writer.writerow([start+timedelta(hours=hour), "", "0123456789A", "쇼츠", "채널", hour**2, 15])
            growth, timeline = {}, {}
            self.assertEqual(d.load_catalog(path, timeline=timeline, growth=growth), d.load(path))
            self.assertEqual(len(timeline["0123456789A"]), 30)
            self.assertEqual([views for _, views in timeline["0123456789A"][-25:]],
                             [hour**2 for hour in range(24, 49)])
            self.assertEqual(growth, {"0123456789A": [48**2 - 24**2, "2026-12-26 11:00:00", "2026-12-27 11:00:00"]})

    def test_hourly_sample_prioritizes_recent_actual_points_and_counter_corrections(self):
        end = datetime(2026, 12, 28, 16, 32)
        def point(minutes, views):
            return (str(end - timedelta(minutes=minutes)), views)
        old = [point(i * 1440, 50 - i) for i in reversed(range(2, 40))]
        recent = [point(i, 5000 - i) for i in reversed(range(0, 1441, 10))]
        points = old + recent
        sampled = d.compact_timeline(points)
        self.assertEqual(len(sampled), 30)
        self.assertEqual(sampled[0], old[0])
        self.assertEqual(sampled[-25:], recent[::6])
        self.assertEqual(d.compact_timeline(sampled), sampled)
        points[-2] = point(10, 4900)
        corrected = d.compact_timeline(points)
        self.assertTrue(set(points[-3:]).issubset(corrected))
        self.assertTrue(set(corrected).issubset(points))
        self.assertEqual(corrected, sorted(set(corrected)))
        self.assertEqual(len(corrected), 30)

    def test_day_growth_gaps_freshness_and_month_boundary(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shorts_history.csv"
            jan = path.parent / "history" / "shorts_2027-01.csv"
            jan.parent.mkdir()
            latest = datetime(2027, 1, 1, 7)
            with path.open("w", encoding="utf8", newline="") as old, jan.open("w", encoding="utf8", newline="") as new:
                prev, current = csv.writer(old), csv.writer(new)
                for w in (prev, current):
                    w.writerow("timestamp,keyword,video_id,title,channel_title,view_count,duration_sec".split(","))
                for key, age, gap, views in (
                    ("A", 0, 22 * 3600, 500), ("B", 6 * 3600, 26 * 3600, 90),
                    ("C", 0, 24 * 3600, 100), ("D", 0, 22 * 3600 - 1, 600),
                    ("E", 0, 26 * 3600 + 1, 700), ("F", 6 * 3600 + 1, 24 * 3600, 800),
                    ("G", 0, None, 900),
                ):
                    end = latest - timedelta(seconds=age)
                    video = ["", "0123456789"+key, "영상", "채널"]
                    if gap:
                        prev.writerow([end - timedelta(seconds=gap), *video, 100, 15])
                    current.writerow([end, *video, views, 15])
            growth, timeline = {}, {}
            d.load_catalog(path, timeline=timeline, growth=growth)
            self.assertEqual(timeline, {})
            self.assertEqual(growth, {
                "0123456789A": [400, "2026-12-31 18:00:00", "2027-01-01 16:00:00"],
                "0123456789B": [-10, "2026-12-31 08:00:00", "2027-01-01 10:00:00"],
                "0123456789C": [0, "2026-12-31 16:00:00", "2027-01-01 16:00:00"],
            })
            standalone = {}
            d.load_catalog(path, growth=standalone)
            self.assertEqual(standalone, growth)

    def test_chart_uses_only_observed_points_in_order(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shorts_history.csv"
            with path.open("w", encoding="utf-8", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(["timestamp", "keyword", "video_id", "title", "channel_title", "view_count", "duration_sec"])
                for n in reversed(range(52)):
                    writer.writerow([f"2026-12-01 01:{n:02}:00", "", "0123456789A", "제목", "채널", n**2, 23])
                writer.writerow(["2026-12-01 03:00:00", "", "0123456789B", "제목", "채널", 100, 23])
            timeline = {}
            self.assertEqual(d.load_catalog(path, timeline=timeline), d.load(path))
            self.assertNotIn("0123456789B", timeline)
            pts = timeline["0123456789A"]
            self.assertEqual(len(pts), 30)
            self.assertEqual(pts[0], ("2026-12-01 10:00:00", 0))
            self.assertEqual(pts[-1], ("2026-12-01 10:51:00", 51**2))
            self.assertEqual(pts, sorted(pts))
            for stamp, views in pts:
                self.assertEqual(int(stamp[-5:-3])**2, views)

    def test_order(self):
        with tempfile.TemporaryDirectory() as base:
            p = Path(base) / "small.csv"
            self.assertEqual(d.load(p), [])
            with p.open("w", newline="", encoding="utf-8-sig") as fp:
                wr = csv.writer(fp)
                wr.writerow("timestamp,keyword,video_id,title,channel_title,view_count,duration_sec".split(","))
                for i in [2, 5, 1, 4, 3]:
                    wr.writerow([f"2026-12-0{i} 00:00:00", "조회수", "0123456789A", f"영상, {i}", "채널", i * 1000, 21])
                wr.writerow(["2026-12-04 00:00:00", "키워드", "1234567890B", "테스트", "채널2", "1,235", "10.0"])
                wr.writerow(["xx", "", "1234567890C", "test", "", "", 0])
            a, b = d.load(p)
            self.assertEqual(a, ["0123456789A", "영상, 5", "채널", 5000, 21, "2026-12-05 09:00:00",
                                 "2026-12-01 09:00:00", 1000, "조회수", None, "", None, None, "", ""])
            self.assertEqual(b[3:5], [1235, 10])
            self.assertEqual(b[3], b[7])
            p.write_text("bad", encoding="utf-8")
            with self.assertRaises(ValueError):
                d.load(p)

    def test_legacy_duration(self):
        with tempfile.TemporaryDirectory() as base:
            path = Path(base) / "legacy.csv"
            with path.open("w", encoding="utf-8", newline="") as fp:
                w = csv.writer(fp)
                w.writerow("timestamp,keyword,video_id,title,channel_title,view_count,duration_sec".split(","))
                w.writerow(["2026-12-31 16:03:12", "테스트", "0123456789A", "영상", "채널", 99, 60])
            before = path.read_bytes()
            rows = d.load(path)
            self.assertEqual(rows[0][4:7], [0, "2027-01-01 01:03:12", "2027-01-01 01:03:12"])
            self.assertEqual(d.sample(rows), rows)
            self.assertEqual(before, path.read_bytes())

    def test_extended_header_mixed_rows(self):
        with tempfile.TemporaryDirectory() as base:
            path = Path(base) / "mixed.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as fp:
                w = csv.writer(fp)
                w.writerow(("timestamp,keyword,video_id,title,channel_title,view_count,duration_sec,"
                            "published_at,subscriber_count,like_count,comment_count,country,channel_id").split(","))
                w.writerow(["2026-12-21 11:00:00", "테스트", "0123456789A", "최근", "채널", 999, 60,
                            "2026-12-01T03:11:42Z", "1,000", 126, 19, "KR", "UC123"])
                w.writerow(["2026-12-09 11:00:00", "테스트", "0123456789A", "과거", "채널", 100, 60])
                w.writerow(["2026-12-20 11:00:00", "테스트", "0123456789A", "중간", "채널", 555, 60,
                            "2026-12-01T03:11:42Z", 900, 12, 9, "KR", "UC123"])
                w.writerow(["2026-12-19 11:00:00", "테스트", "0123456789B", "이전", "채널", 444, 60])
                w.writerow(["2026-12-18 11:00:00", "테스트", "0123456789C", "이전", "채널", 222, 60] + [""]*6)
                w.writerow(["2026-12-17T17:00:00+09:00", "테스트", "0123456789D", "이전", "채널", 111, 60,
                            "2026-12-01T03:11:42Z", "", 0, 0, "", "UC456"])
            a,b,c,e = d.load(path)
            self.assertEqual(a[3:], [999, 60, "2026-12-21 20:00:00", "2026-12-09 20:00:00", 100, "테스트",
                                     1000, "2026-12-01T03:11:42Z", 126, 19, "KR", "UC123"])
            self.assertEqual([b[4], c[4], e[4]], [0, 0, 60])
            self.assertIsNone(e[9])
            self.assertEqual(e[11:13], [0, 0])
            self.assertEqual(e[5], "2026-12-17 17:00:00")

    def test_sample(self):
        ts = "2026-12-21 00:00:00"
        rows = [[f"{i:011}", rx.pattern.split("|")[0], f"channel {i%5}", i, 30, ts, ts, i, "", None, "", 0, 0, "", ""]
                for i in range(10) for rx in d.TOPICS]
        for i,r in enumerate(rows):
            r[0] = f"{i:011}"
        preview = d.sample(rows)
        self.assertLessEqual(len(preview), 24)
        self.assertEqual(len({r[2] for r in preview[:3]}), 3)
        self.assertTrue(all(any(rx.search(row[1]) for row in preview) for rx in d.TOPICS))
        self.assertEqual(d.sample([]), [])

    def test_catalog(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root) / "shorts_history.csv"
            history = base.parent / "history"
            history.mkdir()
            self.assertEqual(d.files_for(str(base)), [base])
            self.assertEqual(d.load_catalog(base), [])
            jan = history / "shorts_2027-01.csv"
            feb = history / "shorts_2027-02.csv"
            for name in ("shorts_2026-12.csv", "shorts_2027-00.csv", "shorts_2027-13.csv",
                         "shorts_2027-1.csv", "shorts_2027-12.copy.csv", "other_2027-01.csv"):
                (history / name).write_text("bad")
            (history / "shorts_2027-09.csv").mkdir()

            def write(path, stamp, views, extra=()):
                with path.open("w", encoding="utf-8-sig", newline="") as fp:
                    writer = csv.writer(fp)
                    header = "timestamp,keyword,video_id,title,channel_title,view_count,duration_sec".split(",")
                    writer.writerow(header + (list(d.METADATA) if extra else []))
                    writer.writerow([stamp, "쇼츠", "0123456789A", "영상", "채널", views, 58, *extra])

            write(feb, "2027-02-01 00:00:00", 750)
            write(jan, "2027-01-01 00:00:00", 500, ["2026-11-01T00:00:00Z", 88, 17, 2, "KR", "UC123"])
            write(base, "2026-12-01 00:00:00", 250)
            self.assertEqual(d.files_for(base), [base, jan, feb])
            self.assertEqual(d.load(base)[0][3], 250)
            row, = d.load_catalog(base)
            self.assertEqual(row[3:8], [750, 58, "2027-02-01 09:00:00", "2026-12-01 09:00:00", 250])
            # Reuse channel metadata, never older engagement on new views.
            self.assertEqual(row[9:], [88, "2026-11-01T00:00:00Z", None, None, "KR", "UC123"])
            write(feb, "2027-02-11 01:00:00", 1000, ["2026-11-01T00:00:00Z", 92, 38, 4, "KR", "UC123"])
            row, = d.load_catalog(base)
            self.assertEqual(row[3:8], [1000, 58, "2027-02-11 10:00:00", "2026-12-01 09:00:00", 250])
            self.assertEqual(row[9:], [92, "2026-11-01T00:00:00Z", 38, 4, "KR", "UC123"])

    def test_preview_mixed_formats(self):
        latest = "2027-01-05 00:00:00"
        first = "2027-01-03 00:00:00"
        def row(i, length, channel, views, subs):
            return [f"{i:011}", "영상", channel, views, length, latest, first, 100, "", subs, "", 0, 0, "", ""]
        shorts = [row(1, 21, "대형", 99_999_999, 100_001), row(2, 32, "비공개", 999_999, None),
                  row(3, 45, "가", 1001, 100_000), row(4, 180, "가", 501, 100_000),
                  row(5, 22, "나", 401, 7000), row(6, 45, "다", 301, 80_000)]
        longs = [row(i, 181, f"롱폼 {i%3}", i*1000, None) for i in range(7, 12)]
        preview = d.sample(shorts + longs)
        self.assertEqual([r[2] for r in preview[:3]], ["가", "나", "다"])
        self.assertEqual(sum(r[4] > 180 for r in preview), 3)
        self.assertTrue(all(r[4] > 180 for r in preview[-3:]))
        self.assertEqual(len({r[2] for r in preview[-3:]}), 3)
        self.assertLessEqual(len(preview), 24)
        self.assertEqual(len(d.sample(longs)), 3)
        self.assertEqual(d.sample(longs[:1]), longs[:1])

    @patch("shortdata._fetch")
    def test_mock_search(self, fetch):
        ids = ["abcdefg0123", "hijklmn4567", "opqrstu8910", "99998765432"]
        videos = [{"id": v, "snippet": {"channelId": "1" if i else "2", "title": "먹방",
                  "channelTitle": "연예인", "publishedAt": "2026-12-15T01:23:45Z"},
                  "statistics": {"viewCount": "100", "commentCount": "3"},
                  "contentDetails": {"duration": duration}} for i,(v,duration) in
                  enumerate(zip(ids, ["PT30S", "PT3M", "PT3M1S"]))]
        channels = [{"id": "1", "snippet": {"country": "KR"}, "statistics": {"subscriberCount": "123"}},
                    {"id": "2", "statistics": {"subscriberCount": "100", "hiddenSubscriberCount": True}}]
        fetch.side_effect = [[{"id": {"videoId": v}} for v in ids], videos[::-1], channels] * 2
        a, b = d.youtube("mock", "검색")
        self.assertEqual(a[0], ids[0])
        self.assertIsNone(a[9])
        self.assertEqual(b[9:], [123, "2026-12-15T01:23:45Z", None, 3, "KR", "1"])
        self.assertEqual(b[4], 180)
        self.assertEqual(a[5], a[6])
        self.assertEqual(a[7], 100)
        self.assertIn("publishedAfter", fetch.call_args_list[0].kwargs)
        c, = d.youtube("mock", "검색", days=0, longform=True)
        self.assertEqual(c[4], 181)
        self.assertNotIn("publishedAfter", fetch.call_args_list[3].kwargs)
        self.assertEqual(d._seconds("P1DT1H30M22S"), 91822)
        self.assertEqual(d._seconds("P2D"), 172800)

    @patch("shortdata._fetch")
    def test_missing_counts_are_not_invented(self, fetch):
        stats = [{}, {"viewCount": 0, "likeCount": "0"}, {"viewCount": "10", "commentCount": "bad"}]
        videos = [{"id": str(i).zfill(11), "statistics": s, "snippet": {"channelId": "UC"},
                   "contentDetails": {"duration": "PT17S"}} for i,s in enumerate(stats)]
        fetch.side_effect = [videos, []]
        a, b = d.video_details("mock", [v["id"] for v in videos])
        self.assertEqual((a[3], a[11:13]), (0, [0, None]))
        self.assertEqual((b[3], b[11:13]), (10, [None, None]))
        self.assertEqual(fetch.call_count, 2)

    @patch("shortdata.http.client.HTTPSConnection")
    def test_only_confirmed_daily_search_quota_is_a_pause_signal(self, connection):
        response = connection.return_value.getresponse.return_value
        for status, endpoint, reason, expected in (
            (403, "search", "quotaExceeded", d.SearchQuotaError),
            (429, "search", "dailyLimitExceeded", d.SearchQuotaError),
            (403, "search", "forbidden", ValueError),
            (429, "search", "rateLimitExceeded", ValueError),
            (403, "videos", "quotaExceeded", ValueError),
            (429, "channels", "dailyLimitExceeded", ValueError),
        ):
            with self.subTest(status=status, endpoint=endpoint, reason=reason):
                response.status = status
                response.read.return_value = (
                    '{"error":{"errors":[{"reason" : "%s","message":"private message"}]}}' % reason
                ).encode()
                with self.assertRaises(ValueError) as error:
                    d._fetch("mockSecret", endpoint)
                self.assertIs(type(error.exception), expected)
                self.assertNotIn("private message", str(error.exception))
                self.assertNotIn("mockSecret", str(error.exception))

    @patch("shortdata.http.client.HTTPSConnection")
    def test_safe_error(self, connection):
        conn = connection.return_value
        conn.getresponse.return_value.status = 403
        conn.getresponse.return_value.read.return_value = b"mockSecret"
        with self.assertRaises(ValueError) as err:
            d.youtube("mockSecret", "감자 & 사과")
        self.assertNotIn("mockSecret", str(err.exception))
        path = conn.request.call_args.args[1]
        self.assertNotIn("mockSecret", path)
        self.assertEqual(parse_qs(urlparse(path).query)["q"], ["감자 & 사과"])
        self.assertEqual(conn.request.call_args.kwargs["headers"]["X-Goog-Api-Key"], "mockSecret")
        self.assertEqual(connection.call_args.args[0], "www.googleapis.com")
        conn.close.assert_called_once()

    @patch("shortdata.http.client.HTTPSConnection")
    def test_invalid(self, conn):
        for args in [("", "foo"), ("test", ""), ("test", "a", "x"), ("test", "b", "date", -1)]:
            with self.assertRaises(ValueError):
                d.youtube(*args)
        conn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
