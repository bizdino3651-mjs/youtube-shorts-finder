import unittest
from unittest.mock import patch

from drama import pick
from shortdata import video_details


def video(n, title, channel=None, duration=35):
    channel = str(n if channel is None else channel)
    return [f"v{n:010}", title, "채널 " + channel, 200, duration, "", "", 200,
            "드라마 명장면 개인검색어", None, "", 0, 0, "KR", "UC" + channel]


class DramaTests(unittest.TestCase):
    @patch("shortdata._fetch")
    def test_reviewed_ids_do_not_require_search(self, fetch):
        ids = ["yrbJ1jX9ir4", "pSpReyCVXPs", "Ln0bgWddUJc", "8Q5fAblBR9g"]
        titles = ["장면 | 굿파트너2", "내가 또 #야인시대", "[대왕의 꿈] 승만", "다른 제목"]
        fetch.side_effect = [[dict(id=vid, snippet=dict(title=title, channelTitle=str(i), channelId=str(i)),
                                   contentDetails=dict(duration="PT1M"), statistics=dict(viewCount="235"))
                              for i, (vid, title) in enumerate(zip(ids, titles))], []]
        reserve = video_details("mock", ids)
        self.assertEqual([x.args[1] for x in fetch.call_args_list], ["videos", "channels"])
        result = pick([], [], reserve=reserve)
        self.assertEqual([row[0] for row in result], ids[:3])
        self.assertTrue(all(row[3:5] == [235, 60] for row in result))

    def test_show_channel_and_video_deduplication(self):
        first = video(1, "[눈물의 여왕] 명장면 #드라마 #쇼츠")
        duplicate = video(2, "오늘의 대사 #눈물의여왕 #드라마")
        same_channel = video(3, "장면 #도깨비 #드라마", 1)
        second = video(4, "그날 밤 #도깨비 #드라마")
        third = video(5, "다음 화 #나의아저씨 #드라마")
        chosen = pick([first, duplicate, same_channel, first, second, third], [])
        self.assertEqual([r[0] for r in chosen], [first[0], second[0], third[0]])
        self.assertTrue(all(len(r) == 15 and r[8] == "" for r in chosen))
        self.assertNotEqual(first[8], "")

    def test_filter_unrelated_and_unverified_durations(self):
        rows = [video(1, "영화 명장면 #드라마"), video(2, "드라마 OST 모음"),
                video(3, "드라마틱한 출루 #쇼츠"), video(4, "카페 투어 #shorts"),
                video(5, "드라마 장면", duration=0), video(6, "드라마 대사", duration=181)]
        self.assertEqual(pick(rows, rows), [])

    def test_dedicated_before_fallback_and_limit(self):
        a, b = video(3, "명장면 #시그널", duration=180), video(4, "드라마 #비밀의숲", duration=1)
        catalog = [video(1, "화면 속 풍경"), video(2, "명장면 #쇼츠"), b]
        self.assertEqual([r[0] for r in pick([a], catalog)], [a[0], b[0]])
        self.assertEqual([r[0] for r in pick([a], catalog, 1)], [a[0]])
        self.assertEqual(pick([a], catalog, 0), [])

    def test_rotation_keeps_twelve_distinct_cards(self):
        rows = [video(i, f"드라마 #작품{i} #shorts") for i in range(15)]
        self.assertEqual(len(pick(rows, [])), 12)
        self.assertEqual(len(pick([], rows, 6)), 6)


if __name__ == "__main__":
    unittest.main()
