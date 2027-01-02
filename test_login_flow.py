"""Offline checks of the component boundary with the actual app and catalog."""
import base64
from functools import cache
import gzip
import json
import os
from pathlib import Path
import runpy
import secrets
import sqlite3
import sys
import tempfile
import time
from types import ModuleType
import unittest
from unittest.mock import Mock, patch


APP = Path(__file__).resolve().with_name("app.py")


class Session(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class Stop(BaseException):
    pass


class Rerun(BaseException):
    pass


class LoginFlowTest(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Path, "home", return_value=Path(home)))
        self.enterContext(patch.object(tempfile, "tempdir", home))
        self.enterContext(patch.dict(os.environ, YOUTUBE_API_KEY="", SHORTPA_ADMIN_PASSWORD=""))
        self.network = self.enterContext(patch("socket.create_connection", side_effect=AssertionError))
        st = self.st = ModuleType("streamlit")
        st.session_state, st.query_params, st.secrets = Session(), {}, {}
        st.set_page_config, st.markdown, st.empty = Mock(), Mock(), Mock()
        st.stop, st.rerun = Mock(side_effect=Stop), Mock(side_effect=Rerun)
        st.components = ModuleType("streamlit.components")
        st.components.v1 = ModuleType("streamlit.components.v1")
        st.components.v1.declare_component = lambda *args, **kwargs: self.view
        # app.py reloads local modules on a new revision. Keep other test
        # modules' references intact and share resources across reruns only.
        self.enterContext(patch.dict(sys.modules, {
            m.__name__: m for m in (st, st.components, st.components.v1)
        }))
        for path in APP.parent.glob("*.py"):
            if not path.name.startswith("test_"):
                sys.modules.pop(path.stem, None)
        resources = {}

        def resource(**kwargs):
            def decorate(fn):
                if fn.__name__ == "drama_picks":  # mutable list arguments
                    return fn
                return resources.setdefault(fn.__name__, cache(fn))
            return decorate

        st.cache_resource = resource
        self.key = None
        self.guest = self.dispatch()

    def view(self, *, model, key, default):
        if self.key is None:
            self.key = key
        self.assertEqual(key, self.key)
        self.frames.append(model)
        return self.event

    def dispatch(self, event=None, *, early=True):
        self.event, self.frames = event, []
        if self.key:
            self.st.session_state[self.key] = event if early else None
        for _ in range(3):
            try:
                self.app = runpy.run_path(str(APP))
            except Rerun:
                continue
            except Stop:
                pass
            self.network.assert_not_called()
            return self.frames[-1]
        self.fail("Repeated reruns with the same event")

    def assert_guest(self, model):
        self.assertFalse(model["active"])
        self.assertIsNone(model["user"])
        self.assertFalse(model["admin"])
        self.assertEqual(model["rows"], [])
        self.assertFalse({"packed", "timeline", "channel_charts", "opening"} & model.keys())

    def test_login_retry_open_fallback_and_logout(self):
        self.assert_guest(self.guest)
        self.st.empty.return_value.markdown.assert_called_once()
        self.st.empty.return_value.empty.assert_called_once()
        name, password = "qa_" + secrets.token_hex(5), secrets.token_hex(16)
        self.app["searches"].store.register(name, password)
        login = dict(op="login", nonce=self.guest["nonce"], name=name,
                     password=secrets.token_hex(16), compact=True, ack=True)
        failure = self.dispatch(login)
        self.assert_guest(failure)
        self.assertFalse(failure["feedback"]["ok"])
        self.assertIn("비밀번호", failure["feedback"]["message"])
        self.assertEqual(failure["feedback"]["id"], login["nonce"])

        login.update(password=password, nonce=failure["nonce"])
        # The credential response must precede even the archive revision scan.
        with patch("shortdata.files_for", side_effect=AssertionError):
            opening = self.dispatch(login)
        self.assertEqual(len(self.frames), 1)
        self.assertEqual(set(opening), {"opening", "nonce", "feedback"})
        self.assertTrue(opening["opening"] and opening["feedback"]["ok"])
        self.assertEqual(opening["feedback"]["id"], login["nonce"])
        self.assertNotEqual(opening["nonce"], login["nonce"])
        self.assertNotIn(password, str(opening))

        workspace = dict(op="workspace", nonce=opening["nonce"])
        reply = self.dispatch(workspace)
        self.assertEqual(set(reply), {"nonce", "packed"})
        raw = gzip.decompress(base64.b64decode(reply["packed"], validate=True))
        self.assertNotIn(password.encode(), raw)
        decoded = json.loads(raw)
        self.assertTrue(decoded["active"])
        self.assertEqual(decoded["user"]["name"], name)
        self.assertEqual(decoded["nonce"], opening["nonce"])
        self.assertEqual(decoded["feedback"], opening["feedback"])
        self.assertGreaterEqual(len(decoded["rows"]), 500)
        self.assertEqual(decoded["count"], len(decoded["rows"]))
        self.assertIn("timeline", decoded)

        plain = self.dispatch(dict(workspace, plain=True))
        self.assertEqual(len(self.frames), 1)
        self.assertNotIn("packed", plain)
        self.assertEqual(plain["nonce"], opening["nonce"])
        self.assertEqual(plain["user"], decoded["user"])
        self.assertEqual(plain["rows"], decoded["rows"])
        logged_out = self.dispatch(dict(op="logout", nonce=plain["nonce"]))
        self.assert_guest(logged_out)
        self.assertEqual(logged_out["feedback"]["op"], "logout")
        for stale in (login, workspace):
            replay = self.dispatch(stale)
            self.assert_guest(replay)
            self.assertEqual(replay["nonce"], logged_out["nonce"])

    def test_return_value_only_and_session_expiry_before_workspace(self):
        # Older component versions deliver submits only as view's return value.
        event = dict(op="register", nonce=self.guest["nonce"], ack=True, compact=True,
                     name="qa_" + secrets.token_hex(5), password=secrets.token_hex(16))
        opening = self.dispatch(event, early=False)
        self.assertTrue(opening["opening"] and opening["feedback"]["ok"])
        self.st.session_state.shortpa_session["until"] = 0
        self.assert_guest(self.dispatch(dict(op="workspace", nonce=opening["nonce"])))

    def test_member_ticket_rotation_access_recheck_and_logout(self):
        self.assert_guest(self.guest)
        name = "qa_" + secrets.token_hex(5)
        opening = self.dispatch(dict(op="register", nonce=self.guest["nonce"], name=name,
                                     password=secrets.token_hex(16), ack=True, resume=True))
        ticket = opening["ticket"]
        self.assertNotIn(name, ticket)
        original = self.st.session_state.shortpa_session
        self.assertNotIn(ticket, str(self.app["tickets"].entries))
        self.st.session_state = Session()
        guest = self.dispatch()
        self.assert_guest(guest)
        resume = dict(op="resume", ticket=ticket, nonce=guest["nonce"])
        ack = self.dispatch(resume)
        self.assertNotEqual(ticket, ack["ticket"])
        self.assertNotIn("rows", ack)
        self.assertEqual(self.st.session_state.shortpa_session["until"], original["until"])
        store = self.app["searches"].store
        with store._db(True) as db:
            db.execute("UPDATE members SET state='suspended' WHERE name=?", (name,))
        reply = self.dispatch(dict(op="workspace", nonce=ack["nonce"]))
        self.assertFalse(reply["active"])
        self.assertEqual(reply["user"]["state"], "suspended")
        self.assertNotIn("pulse_stamp", reply)
        self.assert_guest(self.dispatch(dict(op="logout", nonce=reply["nonce"])))
        for old in (ticket, ack["ticket"], "forged"):
            self.st.session_state = Session()
            guest = self.dispatch()
            rejected = self.dispatch(dict(resume, nonce=guest["nonce"], ticket=old))
            self.assert_guest(rejected)
            self.assertFalse(rejected["feedback"]["ok"])

    def test_no_owner_ticket_or_extension_past_idle_and_absolute_limits(self):
        tickets = self.app["tickets"]
        now = int(time.time())
        self.assertIsNone(tickets.issue(dict(owner=b"x", owner_until=now+100)))
        self.assertIsNone(tickets.issue(dict(name="a", until=now-1)))
        for duration, delay in [(60, 61), (28800, 1801)]:
            with patch("time.time", return_value=now):
                token = tickets.issue(dict(name="a", until=now+duration))
            with patch("time.time", return_value=now+delay):
                self.assertIsNone(tickets.recover(token))

    def test_workspace_failure_reuses_login_and_light_mode_keeps_timing(self):
        name = "qa_" + secrets.token_hex(5)
        opening = self.dispatch(dict(op="register", name=name, nonce=self.guest["nonce"],
                                     password=secrets.token_hex(16), compact=True, ack=True))
        request = dict(op="workspace", nonce=opening["nonce"])
        for code, target, problem in [
            ("database", "membership.Store.member_status", sqlite3.OperationalError("locked")),
            ("catalog", "shortdata.files_for", OSError("private path")),
            ("analysis", "momentum.merge_pulse", ValueError("bad reading")),
        ]:
            with patch(target, side_effect=problem):
                self.assertEqual(self.dispatch(request), dict(workspaceError=code, nonce=opening["nonce"]))
            self.assertEqual(self.st.session_state.shortpa_session["name"], name)
        light = self.dispatch(dict(request, light=True))
        full = self.dispatch(request)
        self.assertLess(len(light["packed"]), len(full["packed"]))
        def unpack(e):
            return json.loads(gzip.decompress(base64.b64decode(e["packed"])))
        reduced, normal = unpack(light), unpack(full)
        self.assertTrue(reduced["light"])
        self.assertFalse(reduced["channel_charts"])
        self.assertTrue(normal["channel_charts"])
        for key in ("user", "rows", "timeline", "video_formats", "channel_map"):
            self.assertEqual(reduced[key], normal[key])

    def test_optional_recommendations_do_not_block(self):
        # Hold the worker before it starts. The UI must receive a pending
        # future without waiting for a network response or a timeout.
        with patch("threading.Thread") as worker, patch("shortdata.video_details", return_value=[]) as fetch:
            task = self.app["drama_reserve"](secrets.token_hex(8), ())
            worker.return_value.start.assert_called_once()
            self.assertFalse(task.done())
            fetch.assert_not_called()
            worker.call_args.kwargs["target"]()
            self.assertEqual(task.result(timeout=0), [])


if __name__ == "__main__":
    unittest.main()
