"""숏파 · Shorts Finder. Public recommendations and a gated test workspace."""
import hashlib
import os
import tempfile
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import shortdata
from membership import Store
from service import Service

ROOT = Path(__file__).resolve().parent
CSV = ROOT / "shorts_history.csv"

st.set_page_config(page_title="숏파 · Shorts Finder", page_icon="👑", layout="wide", initial_sidebar_state="collapsed")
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


@st.cache_resource
def assets(shell, script):
    # Serve a separate static directory. No application files or database are shared.
    folder = Path(tempfile.mkdtemp(prefix="shortpa-ui-"))
    page = shell.replace("/* DISCOVER */", script)
    (folder / "index.html").write_text(page, encoding="utf-8")
    # Give each changed interface a new URL, even in a previously opened browser.
    return str(folder), hashlib.sha256(page.encode("utf-8")).hexdigest()[:12]


@st.cache_resource(max_entries=2)
def catalog(revision):
    items = shortdata.load_catalog(CSV)
    return items, shortdata.sample(items), items[0][5] if items else ""


@st.cache_resource
def database():
    return Store(Path.home() / ".shortpa" / "demo.sqlite3")


def secret(name, section=None):
    try:
        cfg = st.secrets.get(section, {}) if section else st.secrets
        value = cfg.get(name, "")
        if isinstance(value, str) and value.strip():
            return value.strip()
    except Exception:
        pass
    return os.getenv(name, "").strip() if not section else ""


@st.cache_data(ttl=900, max_entries=128, show_spinner=False)
def search(query, order, days, longform, region):
    return shortdata.youtube(api_key, query, order, days, longform, region)


api_key = secret("api_key", "youtube") or secret("YOUTUBE_API_KEY")
admin = secret("password", "admin") or secret("SHORTPA_ADMIN_PASSWORD")
folder, ui_version = assets((ROOT / "index.html").read_text(encoding="utf-8"),
                            (ROOT / "discover.js").read_text(encoding="utf-8"))
view = components.declare_component(f"shortpa_{ui_version}", path=folder)
if "shortpa_session" not in st.session_state:
    st.session_state.shortpa_session = {}
session = st.session_state.shortpa_session
service = Service(database(), session, admin, bool(api_key), search)
rows, preview, latest = catalog(tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size)
                                     for p in shortdata.files_for(CSV) if p.exists()))
try:
    model = service.model(rows, preview, latest)
except ValueError:
    service.reset()
    model = service.model(rows, preview, latest)
model["open_admin"] = st.query_params.get("admin") == "1"
event = view(model=model, default=None, key=f"finder_{ui_version}")
if service.handle(event, rows):
    st.rerun()
