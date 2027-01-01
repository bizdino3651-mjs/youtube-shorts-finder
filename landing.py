"""Read-only introduction derived exclusively from the public hourly catalog."""
from datetime import datetime
import hashlib
import math
import re

from shortdata import VIDEO_ID, files_for


_KOREAN = re.compile("[가-힣]")
_LINK = re.compile(r"https?://|www\.|youtu\.be/|youtube\.com/", re.I)
_SKIP = re.compile(r"뉴스|속보|보도|정치|사망|사고|폭행|성범죄|자살|살인|참사|전쟁|도박|광고|논란|사건|충격")
_CELEB = re.compile(r"장원영|카리나|아이브|에스파|예능|아이돌|직캠")


def revision(base_path):
    """Identify the same history across checkouts, regardless of file mtimes."""
    digest = hashlib.sha256(b"shortpa-landing-v1\0")
    try:
        for path in files_for(base_path):
            part = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    part.update(chunk)
            digest.update(path.name.encode("utf-8") + b"\0" + part.digest())
    except OSError:
        return None
    return digest.hexdigest()


def snapshot(doc, base_path):
    """Read the compact public summary only if it matches every history file."""
    entry = doc.get("landing") if isinstance(doc, dict) else None
    if not isinstance(entry, dict) or not entry.get("revision"):
        return None
    data = entry.get("overview")
    if not isinstance(data, dict) or set(data) != {"videos", "channels", "stamp", "pick", "ranking"}:
        return None
    if (not isinstance(data["stamp"], str) or type(data["videos"]) is not int
            or type(data["channels"]) is not int or not 0 <= data["channels"] <= data["videos"]):
        return None
    pick, ranking = data["pick"], data["ranking"]
    if not isinstance(ranking, list) or len(ranking) > 5:
        return None
    for item in ranking:
        if not isinstance(item, dict) or set(item) != {"c", "sub", "speed"}:
            return None
    if pick is not None:
        if (not isinstance(pick, dict) or set(pick) != {"id", "t", "c", "v", "d", "sub", "speed"}
                or not isinstance(pick["id"], str) or not VIDEO_ID.fullmatch(pick["id"])
                or not isinstance(pick["t"], str) or type(pick["v"]) is not int
                or type(pick["d"]) is not int or not 1 <= pick["d"] <= 180):
            return None
    for item in ranking + ([pick] if pick is not None else []):
        if (not isinstance(item["c"], str)
                or (item["sub"] is not None and type(item["sub"]) is not int)
                or (item["speed"] is not None and type(item["speed"]) not in (int, float))):
            return None
    return data if entry["revision"] == revision(base_path) else None


def overview(rows):
    """One example and up to five channels. Never forward original records."""
    stamp = max((r[5] for r in rows), default="")
    newest = datetime.fromisoformat(stamp) if stamp else None
    channels, totals, info = set(), {}, {}
    best, pick = (False, -math.inf), None
    for row in rows:
        vid, title, name, views, seconds, last, first, previous, _, subs = row[:10]
        name = name.strip()
        channel = row[14] or name
        if not channel:
            continue
        channels.add(channel)
        if not name or _LINK.search(name):
            continue
        if channel not in info or last > info[channel][0]:
            info[channel] = (last, name, subs)
        end = datetime.fromisoformat(last)
        elapsed = (end - datetime.fromisoformat(first)).total_seconds()
        speed = (views - previous) * 86400 / elapsed if elapsed > 0 else None
        if speed is not None:
            totals[channel] = totals.get(channel, 0.0) + speed
        if (not 1 <= seconds <= 180 or not VIDEO_ID.fullmatch(vid)
                or not _KOREAN.search(title) or _LINK.search(title)
                or _SKIP.search(name + " " + title)):
            continue
        score = (math.log10(views + 1) + math.log10(1 + max(0, speed or 0))
                 + 3 * bool(_CELEB.search(title)) + 2 * bool(subs)
                 + 2 * bool(subs and views >= 10 * subs)
                 - min(8, (newest - end).days / 3))
        priority = ((speed or 0) > 0, score)
        if priority > best:
            best = priority
            pick = dict(id=vid, t=title, c=name, v=views, d=seconds, sub=subs, speed=speed)
    ranking = []
    for channel, speed in sorted(totals.items(), key=lambda item: -item[1]):
        _, name, subs = info[channel]
        if speed > 0 and _KOREAN.search(name):
            ranking.append(dict(c=name, sub=subs, speed=speed))
            if len(ranking) == 5:
                break
    return dict(videos=len(rows), channels=len(channels), stamp=stamp, pick=pick, ranking=ranking)
