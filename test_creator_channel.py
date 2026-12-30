"""Offline account isolation, API quota and feed coverage with synthetic accounts only."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import creator_channel
from membership import Store
from service import Service
from video_lookup import VideoLookup


A, B = "UC"+"a"*22, "UC"+"b"*22
ROW = ["v0000000001", "제목", "채널 이름", 3, 15, "", "", 0, "", None, "", 1, 0, "", A]
MAPPED = ["v0000000002", "제목", "다른 채널", *ROW[3:14], ""]


class CreatorTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name)/"synthetic.sqlite")
        self.lookup = VideoLookup("mock", store=self.store)
        self.fetch = self.enterContext(patch("video_lookup._fetch", return_value=[]))
        self.enterContext(patch("membership._ROUNDS", 500))
        self.name = self.store.register("분석회원", "offline-test-only")
        self.svc = self.member(self.name)

    def member(self, name):
        return Service(self.store, dict(name=name, until=time.time()+3600), None,
                       False, None, video_lookup=self.lookup)

    def test_parse(self):
        for url in (A, "https://youtube.com/channel/"+A, "www.youtube.com/channel/"+A+"/shorts/?si=xyz"):
            self.assertEqual(creator_channel.parse(url), A)
        self.assertEqual(creator_channel.parse("https://m.youtube.com/@%EC%88%8F%ED%8C%8C/videos"), "@숏파")
        for invalid in ("https://youtube.com.evil/@test", "https://youtube.com@evil.org/@test",
                        "https://evil.org@youtube.com/@test", "http://youtube.com/@test",
                        "https://www.youtube.com:444/@test", "https://youtube.com/@test%2fadmin",
                        "https://youtube.com/@test/../", "https://youtube.com/@test%00", "https://youtube.com/@%ff",
                        "https://youtu.be/123", "https://youtube.com/channel/@test", "youtube.com/watch?v=test",
                        "javascript:alert(1)", "@bad\nname", A+"1", A[:-1], "채널 이름", None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                creator_channel.parse(invalid)

    def test_persist_replace_clear_and_isolate(self):
        second = self.member(self.store.register("다른회원", "offline-test-only"))
        self.svc.execute("channel_bind", {"channel": A, "name": "다른회원", "title":"변조"}, [ROW])
        self.store = Store(self.store.path)
        fresh = self.member(self.name)
        self.assertEqual(fresh.model([], [], "")["creator_channel"], {"cid": A, "title":"채널 이름"})
        ev = dict(nonce=fresh.s["nonce"], op="channel_bind", channel="https://youtube.com/channel/"+B)
        self.assertTrue(fresh.handle(ev, [MAPPED], channel_map={MAPPED[0]:B}))
        second.execute("channel_clear", {"name": self.name}, [])
        self.assertIsNone(second.model([], [], "")["creator_channel"])
        self.assertEqual(self.svc.model([], [], "")["creator_channel"], {"cid":B, "title":"다른 채널"})
        self.assertEqual(fresh.model([], [], "")["watch_ids"], {})
        fresh.execute("channel_clear", {}, [])
        self.assertIsNone(self.svc.model([], [], "")["creator_channel"])
        self.fetch.assert_not_called()

    def test_owner_independent(self):
        owner = Service(self.store, {}, "test-owner-password", False, None)
        owner.s.update(owner=owner.owner, owner_until=time.time()+60)
        owner.execute("channel_bind", {"channel": A}, [ROW])
        self.assertEqual(owner.model([], [], "")["creator_channel"]["cid"], A)
        self.assertIsNone(self.svc.model([], [], "")["creator_channel"])
        self.svc.execute("channel_clear", {"name": "@owner"}, [])
        self.assertEqual(owner.model([], [], "")["creator_channel"]["cid"], A)

    def test_permissions_and_no_api(self):
        for bad in ({"channel":B}, {"channel":"@abc"}, {"channel":"@제목"}):
            with self.assertRaises(ValueError):
                self.svc.execute("channel_bind", bad, [ROW])
        self.store.set_state(self.name, "suspended")
        for target in (self.svc, self.member(None)):
            target.api = True
            self.assertNotIn("creator_channel", target.model([], [], ""))
            for op in ("channel_bind", "channel_clear"):
                with self.assertRaises(ValueError):
                    target.execute(op, {"channel":"@숏파"}, [ROW])
        self.fetch.assert_not_called()

    def test_handle_quota_and_throttle(self):
        self.svc.api = True
        self.fetch.return_value = [{"id": A, "snippet":{"title":"숏파"}}]
        self.svc.execute("channel_bind", {"channel":"https://youtube.com/@숏파/shorts?si=abc"}, [])
        self.assertEqual(self.fetch.call_args.args, ("mock", "channels"))
        self.assertEqual(self.fetch.call_args.kwargs["forHandle"], "@숏파")
        with self.assertRaisesRegex(ValueError, "5초"):
            self.svc.execute("channel_bind", {"channel":"@다른채널"}, [])
        with patch("video_lookup.DAILY_CALLS", 1), self.assertRaisesRegex(ValueError, "한도"):
            self.member(self.name).video_lookup.channel(B)
        self.assertEqual(self.svc.model([], [], "")["creator_channel"], {"cid":A,"title":"숏파"})
        self.fetch.assert_called_once()

    def test_bad_response_keeps_existing_choice(self):
        self.svc.api = True
        self.svc.execute("channel_bind", {"channel":A}, [ROW])
        self.fetch.return_value = [{"id": A, "snippet":{"title":"일치하지 않음"}}]
        with self.assertRaises(ValueError):
            self.svc.execute("channel_bind", {"channel":B}, [ROW])
        self.assertEqual(self.fetch.call_args.kwargs["id"], B)
        self.assertEqual(self.svc.model([], [], "")["creator_channel"]["title"], ROW[2])

    def test_feed_keeps_alerts_separate(self):
        self.svc.execute("channel_bind", {"channel": A}, [ROW])
        model = self.svc.model([], [], "")
        model.update(timeline={}, growth24={}, video_formats={})
        feed = Mock()
        batch = dict(stamp="2026-12-30 10:00:00", videos=[[ROW[0],"새 쇼츠",40,15,"2026-12-30","short"]])
        feed.read.side_effect = [{A:batch}, {}]
        creator_channel.append_feed(model, {B:"관심 채널"}, feed, self.store)
        self.assertEqual(model["watched"], {B:"관심 채널"})
        self.assertEqual(model["rows"][0][14], A)
        feed.read.reset_mock()
        feed.read.side_effect = [{}]
        creator_channel.append_feed(model, {A:"이미 저장"}, feed, self.store)
        feed.read.assert_called_once_with([A])
