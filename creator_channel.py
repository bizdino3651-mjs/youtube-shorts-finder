"""A member's selected public channel is a preference, never proof of ownership."""
import re
import unicodedata
from urllib.parse import unquote, urlsplit

from channel_stats import CHANNEL
import momentum

_INVALID = "유튜브 채널 주소, @핸들 또는 UC로 시작하는 채널 ID를 입력해 주세요."
_HANDLE = re.compile(r"@[^\W_](?:[\w.·-]{0,28}[^\W_])?")
_PATH = re.compile(r"/(channel/)?([^/]+)(?:/(?:shorts|videos|featured|streams|playlists|community|about))?/?")


def parse(value):
    """Extract a single token. Never follow, fetch or store a submitted URL."""
    if not isinstance(value, str) or len(value) > 512 or any(ord(c) < 32 for c in value):
        raise ValueError(_INVALID)
    value = value.strip()
    if CHANNEL.fullmatch(value):
        return value
    if not value.startswith("@"):
        if "\\" in value or any(c.isspace() for c in value):
            raise ValueError(_INVALID)
        try:
            link = urlsplit(value if "://" in value else "https://" + value)
            part = _PATH.fullmatch(link.path)
            if (link.scheme != "https" or link.netloc.lower() not in
                    {"youtube.com", "www.youtube.com", "m.youtube.com"} or not part):
                raise ValueError
            value = unquote(part[2], errors="strict")
        except ValueError:
            raise ValueError(_INVALID) from None
        if part[1]:
            if CHANNEL.fullmatch(value):
                return value
            raise ValueError(_INVALID)
    value = unicodedata.normalize("NFC", value)
    if not _HANDLE.fullmatch(value):
        raise ValueError(_INVALID)
    return value


def known(token, sources, channel_map):
    """Match a canonical ID, never a title or a handle guessed from a title."""
    if CHANNEL.fullmatch(token):
        for rows in sources:
            for row in rows:
                if (row[14] or channel_map.get(row[0])) == token and isinstance(row[2], str) and row[2].strip():
                    return {"cid": token, "title": row[2].strip()[:200]}
    return None


def append_feed(model, watched, feed, store):
    """Use the existing public upload cache without creating bookmarks or alerts."""
    creator = model.get("creator_channel") if model.get("active") else None
    if creator and creator["cid"] not in watched:
        cid = creator["cid"]
        momentum.append_uploads(model, {cid: creator["title"]}, feed.read([cid]), store)
    # Always restore the watch list and its timestamp, including the empty case.
    momentum.append_uploads(model, watched, feed.read(list(watched)), store)
