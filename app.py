"""숏파 · Shorts Finder. Public recommendations and a gated test workspace."""
import base64
import gzip
import hashlib
import importlib
import json
import os
import secrets
import sqlite3
import sys
import tempfile
import threading
import weakref
from concurrent.futures import Future
from functools import partial
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parent
CSV = ROOT / "shorts_history.csv"
PROFILES = ROOT / "channel_stats.json"
SCHEMA_VERSION = 9

st.set_page_config(page_title="숏파 · Shorts Finder", page_icon="🔥", layout="wide", initial_sidebar_state="collapsed")

boot = st.empty()
if "shortpa_session" not in st.session_state:
    boot.markdown(
        '<div role="status" style="padding:12vh 1rem;text-align:center;color:#5835d6">'
        '<strong>숏파</strong><br>접속 중입니다. 첫 접속에는 시간이 조금 더 걸릴 수 있어요.</div>',
        unsafe_allow_html=True,
    )


@st.cache_resource(max_entries=1, show_spinner=False)
def prepare_analysis_modules(revision):
    # Hot deploys can retain modules from the previous release. Refresh just
    # the changed analysis modules once, in dependency order, without a reboot.
    for name, _ in revision:
        previous = sys.modules.get(name)
        if previous is not None and Path(previous.__file__).resolve() == ROOT / (name + ".py"):
            importlib.reload(previous)
        else:
            importlib.import_module(name)
    return True


analysis_revision = tuple((name, hashlib.sha256((ROOT / (name + ".py")).read_bytes()).hexdigest())
                          for name in ("membership", "shortdata", "landing", "momentum", "watch_feed", "creator_channel", "service",
                                       "video_lookup", "report_data", "watch24"))
prepare_analysis_modules(analysis_revision)

import drama
import landing
import momentum
import creator_channel
import shortdata
import watch24
from video_lookup import VideoLookup
from report_data import apply_report
from watch_feed import WatchFeed
from membership import PRICE, Store
from search_store import SearchStore, refresh_popular
from service import Service, TabTickets

st.markdown("""
<style>
.stApp { background:#f8fafc }
[data-testid="stHeader"],[data-testid="stToolbar"],#MainMenu,footer,
[data-testid="stElementContainer"]:has(style):not(:has(iframe)) { display:none!important }
.stMainBlockContainer,.block-container {padding:0!important;max-width:none!important;margin:0!important}
[data-testid="stVerticalBlock"] {gap:0!important}
iframe[title*="shortpa"],iframe[src*="shortpa"],iframe[data-testid="stCustomComponentV1"] {
    border:0!important;display:block;width:100%!important;height:100vh!important;height:100dvh!important}
[data-testid="stMain"] {overflow:hidden}
</style>""", unsafe_allow_html=True)


@st.cache_resource(show_spinner=False)
def assets(shell, script):
    # Serve a separate static directory. No application files or database are shared.
    folder = Path(tempfile.mkdtemp(prefix="shortpa-ui-"))
    page = shell.replace("/* DISCOVER */", script)
    (folder / "index.html").write_text(page, encoding="utf-8")
    # Give each changed interface a new URL, even in a previously opened browser.
    return str(folder), hashlib.sha256(page.encode("utf-8")).hexdigest()[:12]


@st.cache_resource(max_entries=2, show_spinner=False)
def catalog(revision, analysis_version):
    timeline, growth, windows = {}, {}, {}
    items = shortdata.load_catalog(CSV, timeline=timeline, growth=growth, window_growth=windows)
    return items, shortdata.sample(items), items[0][5] if items else "", timeline, landing.overview(items), growth, windows


@st.cache_resource(ttl=21600, max_entries=1, show_spinner=False)
def drama_reserve(key, clips):
    # Optional recommendations must never block login. Only the public result
    # is shared. The next normal refresh picks it up without polling YouTube.
    result = Future()

    def load():
        try:
            result.set_result(shortdata.video_details(key, clips))
        except Exception:
            result.set_result([])

    if key:
        try:
            threading.Thread(target=load, name="shortpa-reserve", daemon=True).start()
        except RuntimeError:
            result.set_result([])
    else:
        result.set_result([])
    return result


@st.cache_resource(max_entries=3, show_spinner=False)
def drama_picks(revision, drama_stamp, reserve, _featured, _rows):
    return drama.pick(_featured, _rows, reserve=reserve)


@st.cache_resource(max_entries=2, show_spinner=False)
def profiles(revision, profile_revision, analysis_version):
    try:
        doc = json.loads(PROFILES.read_text(encoding="utf-8"))
        if isinstance(doc.get("channels"), dict) and isinstance(doc.get("map"), dict):
            formats = doc.get("formats")
            return doc["channels"], doc["map"], formats if isinstance(formats, dict) else {}, landing.snapshot(doc, CSV)
    except (OSError, ValueError, AttributeError):
        pass
    return {}, {}, {}, None


@st.cache_resource(show_spinner=False)
def database(schema_version):
    return Store(Path.home() / ".shortpa" / "demo.sqlite3")


@st.cache_resource(max_entries=1, show_spinner=False)
def tracking(key, analysis_version):
    return momentum.Pulse(database(SCHEMA_VERSION), key), WatchFeed(key)


def secret(name, section=None):
    try:
        cfg = st.secrets.get(section, {}) if section else st.secrets
        value = cfg.get(name, "")
        if isinstance(value, str) and value.strip():
            return value.strip()
    except Exception:
        pass
    return os.getenv(name, "").strip() if not section else ""


@st.cache_resource(max_entries=1, show_spinner=False)
def shared_search(schema_version, key):
    # Cache across sessions. If the resource is evicted, the weakly referenced
    # worker exits on its next tick. It never calls Streamlit from a thread.
    engine = SearchStore(database(schema_version))
    engine.fetch = None
    if key:
        engine.fetch = partial(shortdata.youtube, key)
        threading.Thread(target=refresh_popular, args=(weakref.ref(engine),),
                         name="shortpa-popular", daemon=True).start()
    return engine


@st.cache_resource(max_entries=1, show_spinner=False)
def url_analysis(key, analysis_version):
    return VideoLookup(key, store=database(SCHEMA_VERSION))


@st.cache_resource(max_entries=1, show_spinner=False)
def background_observer(key, analysis_version):
    return watch24.launch(database(SCHEMA_VERSION), key, "shortpa")


def transport(model, compact):
    """Compress only a checked, session-specific response. Never cache it."""
    if not compact or not model["active"] or len(model["rows"]) < 500:
        return model
    raw = json.dumps(model, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {"nonce": model["nonce"], "packed": base64.b64encode(gzip.compress(raw, compresslevel=5)).decode("ascii")}


@st.cache_resource(max_entries=1, show_spinner=False)
def tab_tickets(schema_version):
    return TabTickets()


def handle_auth(event):
    if not isinstance(event, dict) or event.get("nonce") != session["nonce"]:
        return False
    if event.get("op") == "resume":
        if session.get("name") or service.admin():
            return False
        # A valid ticket restores only a previously authenticated identity.
        # Service.model rechecks the DB and pass before sending any data.
        identity = tickets.recover(event.get("ticket"))
        session["nonce"] = secrets.token_hex(16)
        if identity is None:
            session["feedback"] = dict(id=event["nonce"], op="login", ok=False,
                                       message="로그인 복구 시간이 지났거나 서버가 다시 시작됐어요. 다시 로그인해 주세요.")
            return True
        service.reset()
        session.update(name=identity[0], until=identity[1], compact=event.get("compact") is True,
                       ack=True, offer_ticket=True,
                       feedback=dict(id=event["nonce"], op="resume", ok=True, message="로그인을 복구했어요."))
        return True
    if event.get("op") not in ("login", "register", "owner", "logout"):
        return False
    if not service.handle(event, []):
        return False
    if session["feedback"]["ok"]:
        tickets.revoke(session)
        opening = event["op"] != "logout"
        session["compact"] = opening and event.get("compact") is True
        session["ack"] = opening and event.get("ack") is True
        session["offer_ticket"] = session["ack"] and event.get("resume") is True and not service.admin()
    return True


api_key = secret("api_key", "youtube") or secret("YOUTUBE_API_KEY")
admin = secret("password", "admin") or secret("SHORTPA_ADMIN_PASSWORD")
ui_scripts = ("discover.js", "speed_core.js", "related_tools.js", "url_report.js", "timing.js", "signals.js", "studio.js")
folder, ui_version = assets(
    (ROOT / "index.html").read_text(encoding="utf-8").replace(
        "/* TIMING_STYLE */", (ROOT / "timing.css").read_text(encoding="utf-8")),
    "\n;\n".join((ROOT / name).read_text(encoding="utf-8") for name in ui_scripts),
)
view = components.declare_component(f"shortpa_{ui_version}", path=folder)
if "shortpa_session" not in st.session_state:
    st.session_state.shortpa_session = {}
session = st.session_state.shortpa_session
tickets = tab_tickets(SCHEMA_VERSION)
widget_key = f"finder_{ui_version}"


def unavailable(stage):
    nonce = session.setdefault("nonce", secrets.token_hex(16))
    view(model={"nonce": nonce, "workspaceError": stage}, default=None, key=widget_key)
    boot.empty()
    st.stop()


try:
    searches = shared_search(SCHEMA_VERSION, api_key)
    service = Service(searches.store, session, admin, bool(api_key), searches.fetch, search_store=searches,
                      video_lookup=url_analysis(api_key, analysis_revision),
                      observer=background_observer(api_key, analysis_revision))
except (sqlite3.Error, OSError):
    unavailable("database")

# A keyed Streamlit component may already have delivered a new submit. Consume
# it once, before rendering the previous screen. Service.handle checks the nonce.
incoming = st.session_state.get(widget_key)
handle_auth(incoming)
if session.pop("ack", False):
    # Acknowledge first, without any private rows. The browser requests its
    # workspace with a password-free message. Access is checked again below.
    opening = {"opening": True, "nonce": session["nonce"], "feedback": session["feedback"]}
    if session.pop("offer_ticket", False):
        opening["ticket"] = tickets.issue(session)
    view(model=opening, default=None, key=widget_key)
    boot.empty()
    st.stop()

# Handle transport preferences before serializing a large response.
workspace = (isinstance(incoming, dict) and incoming.get("op") == "workspace"
             and incoming.get("nonce") == session["nonce"])
light = workspace and incoming.get("light") is True
if workspace and incoming.get("plain") is True:
    session["compact"] = False

stage = "catalog"
try:
    revision = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size)
                     for p in shortdata.files_for(CSV) if p.exists())
    channels, vid_channels, formats, overview = profiles(
        revision, PROFILES.stat().st_mtime_ns if PROFILES.exists() else None, analysis_revision)
    rows, preview, latest = [], [], ""
    # Skip the historical charts entirely on the public page once the scheduled
    # collector has published a matching summary. Old snapshots still work.
    if session.get("name") or service.admin() or overview is None:
        rows, preview, latest, timeline, overview, archive_growth, windows = catalog(revision, analysis_revision)
    stage = "member"
    model = service.model(rows, preview, latest)
    model["monthly_price"] = PRICE
    dramas = []
    if not model["admin"] and model["user"] is None:
        tickets.revoke(session)
        service.reset()
        # Public, read-only summary derived solely from the scheduled catalog.
        model["overview"] = overview
    else:
        stage = "analysis"
        tickets.touch(session)
        try:
            featured = searches.drama_results()
            model["search_paused"] = searches.paused()
        except (sqlite3.Error, ValueError, OSError):
            featured = {"rows": [], "stamp": 0}
        model["drama_stamp"] = featured["stamp"]
        reserve = []
        if len(drama.pick(featured["rows"], [], 6)) < 6:
            task = drama_reserve(api_key, tuple(drama.FEATURES))
            if task.done():
                reserve = task.result()
        dramas = drama_picks(revision, featured["stamp"], reserve, featured["rows"], rows)
        model["drama_ids"] = [row[0] for row in dramas]
        model["drama_checked"] = reserve[0][5] if reserve else ""
        model["drama_names"] = {vid: drama.FEATURES[vid] for vid in model["drama_ids"] if vid in drama.FEATURES}
        present = {row[0] for row in model["rows"]}
        additional = [row for row in dramas if row[0] not in present]
        if additional:
            model["rows"] = model["rows"] + additional
            if model["active"]:
                model["count"] = len(model["rows"])
        # Restrict preview charts to the same video and channel IDs as the preview.
        shown = model["rows"] + model.get("live", [])
        model["video_formats"] = {
            r[0]: info[:2] for r in shown
            if isinstance(info := formats.get(r[0]), list) and len(info) == 3
        }
        model["channel_map"] = {r[0]: vid_channels[r[0]] for r in shown if r[0] in vid_channels}
        shown_channels = {r[14] or vid_channels.get(r[0]) for r in shown}
        if light:
            model["light"] = True
        model["channel_charts"] = {} if light else {c: channels[c] for c in shown_channels if c and c in channels}
        model["timeline"] = {r[0]: timeline[r[0]] for r in model["rows"] if r[0] in timeline}
        if model["active"]:
            pulse, feed = tracking(api_key, analysis_revision)
            snapshot, model["pulse_stamp"] = pulse.read(rows, formats, timeline)
            model["pulse_status"] = pulse.status()
            model["window_growth"] = {period: dict(counts) for period, counts in windows.items()}
            momentum.merge_pulse(model, snapshot, archive_growth, model["server_time"])
            tracked = momentum.watched_channels(model)
            creator_channel.append_feed(model, tracked, feed, searches.store)
            url_result = model.get("url_result")
            apply_report(model)
            momentum.refresh_growth(model, url_result)
            model["spike_threshold"] = momentum.SPIKE
    model["open_admin"] = st.query_params.get("admin") == "1"
    model["manage_members"] = model["open_admin"] and st.query_params.get("manage") == "1"
    model["open_register"] = st.query_params.get("join") == "1"
    model["open_account"] = st.query_params.get("account") == "1"
    model["open_analysis"] = st.query_params.get("analysis") == "1"
    model["open_timing"] = st.query_params.get("timing") == "1"
    stage = "transfer"
    response = transport(model, session.get("compact"))
except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
    # A transient failure never grants access or invalidates valid credentials.
    # Do not expose exception text, credentials, or a partially built model.
    unavailable("database" if isinstance(exc, sqlite3.Error) else stage)

event = view(model=response, default=None, key=widget_key)
boot.empty()
# Some component versions only provide the submit as the return value. Never
# replay an old form submission or interpret a transport message as an action.
if isinstance(event, dict) and event.get("op") == "workspace":
    if event.get("nonce") == session["nonce"] and event.get("plain") is True and session.get("compact"):
        session["compact"] = False
        st.rerun()
    st.stop()
if handle_auth(event):
    st.rerun()
lookup = model["rows"] if isinstance(event, dict) and event.get("op") in ("favorite", "mark", "channel_bind") else rows
if service.handle(event, lookup, channel_map=model.get("channel_map")):
    st.rerun()
