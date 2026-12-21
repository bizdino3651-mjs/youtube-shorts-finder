"""Read-only introduction derived exclusively from the public hourly catalog."""
from datetime import datetime
import math
import re

from shortdata import VIDEO_ID


_KOREAN = re.compile("[가-힣]")
_LINK = re.compile(r"https?://|www\.|youtu\.be/|youtube\.com/", re.I)
_SKIP = re.compile(r"뉴스|속보|보도|정치|사망|사고|폭행|성범죄|자살|살인|참사|전쟁|도박|광고|논란|사건|충격")
_CELEB = re.compile(r"장원영|카리나|아이브|에스파|예능|아이돌|직캠")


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
