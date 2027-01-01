import unittest
from unittest.mock import patch

from landing import overview, snapshot


def row(n, title="화제의 영상", channel="채널", seconds=45, views=200, old=100,
        subscribers=10, first="2026-12-19 10:00:00", last="2026-12-21 10:00:00"):
    return [f"v{n:010}", title, channel, views, seconds, last, first, old,
            "private term", subscribers, "date", 3, 2, "KR", "UC" + channel]


class LandingTest(unittest.TestCase):
    @patch("landing.revision", return_value="same")
    def test_guest_snapshot_rejects_missing_malformed_or_nonpublic_fields(self, revision):
        for invalid in (None, {}, {"landing": None}, {"landing": {"overview": {}}}):
            self.assertIsNone(snapshot(invalid, "unused"))
        revision.assert_not_called()
        summary = overview([row(1)])
        doc = {"landing": {"overview": summary, "revision": "same"}}
        self.assertEqual(snapshot(doc, "unused"), summary)
        summary["pick"]["keyword"] = "private term"
        self.assertIsNone(snapshot(doc, "unused"))
        summary["pick"] = None
        summary["ranking"] = [{"c": {}, "sub": None, "speed": 5}]
        self.assertIsNone(snapshot(doc, "unused"))
        summary.update(overview([]))
        self.assertEqual(snapshot(doc, "unused"), overview([]))
        revision.return_value = None
        self.assertIsNone(snapshot(doc, "unused"))

    def test_empty_and_missing_measurements(self):
        self.assertEqual(overview([]), dict(videos=0, channels=0, stamp="", pick=None, ranking=[]))
        result = overview([row(1, subscribers=None, first="2026-12-21 10:00:00")])
        self.assertIsNone(result["pick"]["sub"])
        self.assertIsNone(result["pick"]["speed"])
        self.assertEqual(result["ranking"], [])

    def test_guest_fields_and_selection(self):
        source = [row(1, "카리나의 가방", views=2000), row(2, "장원영 속보", views=10**8),
                  row(3, seconds=0), row(4, seconds=181),
                  row(5, "방송 https://example.org", views=10**8), row(6, channel="다른 채널")]
        result = overview(source)
        self.assertEqual(set(result), {"videos", "channels", "stamp", "pick", "ranking"})
        self.assertEqual((result["videos"], result["channels"]), (6, 2))
        self.assertEqual(result["pick"], dict(id=source[0][0], t="카리나의 가방", c="채널",
                                             v=2000, d=45, sub=10, speed=950.0))
        self.assertNotIn("private term", str(result))
        self.assertNotIn("https://", str(result))
        self.assertIsNone(overview(source[1:5])["pick"])

    def test_net_per_channel_rates_and_top_five(self):
        source = [row(i, channel=f"채널{i}", views=100 + i * 20) for i in range(1, 8)]
        source += [row(8, channel="채널7", views=20, subscribers=12, last="2026-12-21 11:00:00",
                       first="2026-12-19 11:00:00"), row(9, channel="English", views=10000)]
        result = overview(source)
        self.assertEqual(result["stamp"], "2026-12-21 11:00:00")
        self.assertEqual([r["speed"] for r in result["ranking"]], [60, 50, 40, 30, 30])
        self.assertIn(dict(c="채널7", sub=12, speed=30), result["ranking"])


if __name__ == "__main__":
    unittest.main()
