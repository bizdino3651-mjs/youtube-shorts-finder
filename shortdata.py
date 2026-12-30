"""Video history and YouTube search for 숏파.

Each row contains id, title, channel, views, seconds, last/first observation
times (KST), initial views, keyword, subscribers, upload time (ISO), likes,
comments, country and channel ID. Unavailable counts stay null.
"""

import csv
from datetime import datetime, timedelta, timezone
import http.client
import json
import math
from pathlib import Path
import re
from urllib.parse import urlencode


KST = timezone(timedelta(hours=9))
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
FIELDS = {"timestamp", "keyword", "video_id", "title", "channel_title", "view_count", "duration_sec"}
METADATA = ("published_at", "subscriber_count", "like_count", "comment_count", "country", "channel_id")
TOPICS = [
    re.compile(s, re.I) for s in (
        "일상|브이로그|vlog", "예능|아이돌|카리나|장원영|연예|방송|이슈", "영화|애니|드라마",
        "패션|코디|꿀팁|스타일|가방|관리", "웃긴|개그|코미디|웃음|ㅋㅋ|밈", "노래|라이브|음악|무대|댄스",
        "축구|야구|운동|스포츠", "고양이|강아지|댕댕|반려|동물|냥이", "뉴스|정치", "교육|공부|영어",
        "게임|배그", "여행|공항|호텔", "자동차|신차|시승", "기술|아이폰|갤럭시|과학|디지털",
        "추천템|애착템|최애템|내돈내산|왓츠인|쇼핑|구매|착용", "뷰티|메이크업|립밤|화장|피부|크림|향수|틴트",
        "요리|레시피|먹방|맛집|식재료",
    )
]


def _count(value):
    """Public numeric counters can be hidden. Only an explicit zero means zero."""
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,19}|[0-9]{1,3}(?:,[0-9]{3}){1,6}", text):
        return None
    n = int(text.replace(",", ""))
    return n if n <= 2**63 - 1 else None


def files_for(base_path):
    """Base archive, then monthly UTC snapshots starting in January 2027."""
    base = Path(base_path)
    monthly = sorted(
        path for path in (base.parent / "history").glob("shorts_*.csv")
        if re.fullmatch(r"shorts_[0-9]{4}-(0[1-9]|1[0-2])\.csv", path.name)
        and path.name >= "shorts_2027-01.csv" and path.is_file()
    )
    return [base, *monthly]


def load_catalog(base_path, *, timeline=None, growth=None, window_growth=None):
    """Merge snapshots across months. Optional growth maps IDs to [change, start KST, end KST]."""
    return _read_files(files_for(base_path), timeline, growth, window_growth)


def load(path):
    """Read a single CSV without searching for adjacent monthly files."""
    return _read_files([path])


def _day_change(points):
    return _window_change(points, 1)


def _window_change(points, days):
    """Nearest measured endpoints, preserving corrections and observation times."""
    if len(points) < 2:
        return None
    target = timedelta(days=days)
    tolerance = timedelta(hours={1: 2, 7: 6, 30: 12}[days])
    end, current = points[-1]
    last = datetime.fromisoformat(end)
    if last - datetime.fromisoformat(points[0][0]) < target - tolerance:
        return None
    best, result = None, None
    for stamp, views in reversed(points[:-1]):
        interval = last - datetime.fromisoformat(stamp)
        if interval > target + tolerance:
            break
        gap = abs(interval - target)
        if gap <= tolerance and (best is None or gap < best):
            result = [current - views, stamp, end]
            best = gap
            if not gap:
                break
    return result


def compact_timeline(points, *, preserve_latest_pair=False):
    """Keep actual observations near each of the last 24 hours and both endpoints.

    The input is sorted by unique KST timestamps. Compute growth on the full
    observations first. Use the remaining slots to show older history.
    """
    if len(points) <= 30:
        return points
    last = datetime.fromisoformat(points[-1][0])
    # The two newest readings can be in the same hourly bucket. Keep both
    # so the detail view can show the actual change before VPH is available.
    keep = {0, len(points) - 1}
    if preserve_latest_pair:
        keep.add(len(points) - 2)
    # Reserve two slots before sampling the older part of a dense series.
    for days in (7, 30):
        baseline = _window_change(points, days)
        if baseline:
            keep.add(next(i for i, pt in enumerate(points) if pt[0] == baseline[1]))
    hourly = {}
    recent_start = len(points) - 1
    for i in range(len(points) - 1, -1, -1):
        stamp, views = points[i]
        seconds = (last - datetime.fromisoformat(stamp)).total_seconds()
        if seconds > 86400:
            break
        recent_start = i
        hour = int((seconds + 1800) // 3600)
        error = abs(seconds - hour * 3600)
        if hour not in hourly or error < hourly[hour][0]:
            hourly[hour] = error, i
        # Don't smooth a recent counter correction into a spurious rising rate.
        if i and views < points[i - 1][1] and len(keep) <= 28:
            keep.update((i - 1, i))
    for _, index in hourly.values():
        if len(keep) == 30:
            break
        keep.add(index)
    if preserve_latest_pair:
        # Keep a measured long baseline and prioritize intra-hour readings.
        # A long archive must not push the first of 3+ recent samples out.
        if recent_start and len(keep) < 30:
            baseline = min(range(recent_start), key=lambda i: abs(
                (last - datetime.fromisoformat(points[i][0])).total_seconds() - 7 * 86400))
            keep.add(baseline)
        for i in range(len(points) - 1, recent_start - 1, -1):
            if len(keep) == 30:
                break
            keep.add(i)
    for candidates in (range(1, recent_start), range(recent_start, len(points) - 1)):
        if len(keep) == 30:
            break
        pool = [i for i in candidates if i not in keep]
        size = min(len(pool), 30 - len(keep))
        keep.update(pool[int((i + 0.5) * len(pool) / size)] for i in range(size))
    return [points[i] for i in sorted(keep)]


def _read_files(paths, timeline=None, growth=None, window_growth=None):
    found, metadata_stamps = {}, {}
    observations = {} if any(arg is not None for arg in (timeline, growth, window_growth)) else None
    for path in paths:
        _merge(path, found, metadata_stamps, observations)
    rows = sorted(found.values(), key=lambda r: r[5], reverse=True)
    if timeline is not None:
        timeline.clear()
    if growth is not None:
        growth.clear()
    if window_growth is not None:
        window_growth.clear()
        window_growth.update({"7d": {}, "30d": {}})
    if observations and rows:
        latest = datetime.fromisoformat(rows[0][5])
        while observations:
            # Release raw samples as each compact chart is built.
            vid, samples = observations.popitem()
            points = sorted(samples.items())
            # Use all real observations before thinning the chart, even when
            # there are only two points. Stale pairs do not describe today.
            recent = latest - datetime.fromisoformat(points[-1][0]) <= timedelta(hours=6)
            if window_growth is not None and recent:
                for days in (7, 30):
                    delta = _window_change(points, days)
                    if delta is not None:
                        window_growth[f"{days}d"][vid] = delta
            if growth is not None and recent:
                change = _day_change(points)
                if change is not None:
                    growth[vid] = change
            if timeline is None or len(points) < 3:
                continue  # The card itself already carries both endpoints.
            timeline[vid] = compact_timeline(points)
    return rows


def _merge(path, found, metadata_stamps, timeline=None):
    """Read UTC snapshots in any order. Legacy 60-second placeholders become zero."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                return
            if not FIELDS.issubset(reader.fieldnames):
                raise ValueError("수집 파일의 열 이름을 확인해 주세요.")
            for entry in reader:
                vid = (entry["video_id"] or "").strip()
                if not VIDEO_ID.fullmatch(vid):
                    continue
                try:
                    stamp = datetime.fromisoformat(entry["timestamp"].strip())
                    if stamp.tzinfo is None:
                        stamp = stamp.replace(tzinfo=timezone.utc)
                    stamp = stamp.astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
                    views = int(entry["view_count"].replace(",", ""))
                    seconds = int(float(entry["duration_sec"]))
                except (TypeError, ValueError, AttributeError, OverflowError):
                    continue
                if views < 0 or seconds <= 0:
                    continue
                # Updating the header alone leaves old cells empty or absent.
                published, subscribers, likes, comments, country, cid = (
                    (entry.get(col) or "").strip() for col in METADATA
                )
                extended = any((published, subscribers, likes, comments, country, cid))
                if not extended and seconds == 60:
                    seconds = 0
                prev = found.get(vid)
                if timeline is not None:
                    obs = timeline.setdefault(vid, {})
                    if stamp not in obs or extended:
                        obs[stamp] = views
                if prev and stamp < prev[6]:
                    prev[6:8] = [stamp, views]
                if not prev or stamp > prev[5] or (stamp == prev[5] and extended):
                    initial = prev[6:8] if prev else [stamp, views]
                    # Metadata can outlive a sample. Engagement must be observed
                    # alongside this view count, including in legacy archives.
                    extra = prev[9:] if prev else [None, "", None, None, "", ""]
                    extra[2:4] = [_count(likes), _count(comments)]
                    found[vid] = [
                        vid, entry["title"] or "", entry["channel_title"] or "", views,
                        seconds, stamp, *initial, entry["keyword"] or "", *extra,
                    ]
                if extended and stamp >= metadata_stamps.get(vid, ""):
                    metadata_stamps[vid] = stamp
                    found[vid][9:11] = [_count(subscribers), published]
                    found[vid][13:15] = [country, cid]
    except FileNotFoundError:
        return
    except (OSError, UnicodeError, csv.Error):
        raise ValueError("수집 파일을 읽을 수 없습니다. UTF-8 CSV 파일을 확인해 주세요.") from None


def sample(rows):
    """Select diverse short videos and append up to three longer videos."""
    shorts = [r for r in rows if 0 <= r[4] <= 180]
    longer = [r for r in rows if r[4] > 180]
    if not shorts and not longer:
        return []
    latest = datetime.fromisoformat(max(r[5] for r in shorts + longer))

    def rank(r):
        last = datetime.fromisoformat(r[5])
        days = (last - datetime.fromisoformat(r[6])).total_seconds() / 86400
        daily = max(0, r[3] - r[7]) / max(days, 1)
        score = math.log10(1 + r[3]) + math.log10(1 + daily)
        return score + 2 * bool(re.search("[가-힣]", r[1])) - min(4, (latest - last).days / 7)

    def priority(r):
        # Two observations permit a measured growth comparison. A hidden
        # subscriber count is not evidence of a small channel.
        small = r[9] is not None and 0 <= r[9] <= 100_000
        return small and r[5] > r[6] and r[3] > r[7], rank(r)

    shorts.sort(key=priority, reverse=True)
    picks, channels = {}, set()
    for row in shorts:
        key = row[14] or row[2]
        if key and key not in channels:
            picks[row[0]] = row
            channels.add(key)
        if len(picks) >= 3:
            break
    waiting = TOPICS.copy()
    for row in shorts:
        text = " ".join([row[1], row[2], row[8]])
        rest = [rx for rx in waiting if not rx.search(text)]
        if len(rest) != len(waiting):
            picks[row[0]] = row
            waiting = rest
        if not waiting:
            break
    longer.sort(key=rank, reverse=True)
    representatives = {}
    for row in longer:
        representatives.setdefault(row[14] or row[2] or row[0], row)
        if len(representatives) == 3:
            break
    tail = list(representatives.values())
    if len(tail) < 3:
        tail += [r for r in longer if r not in tail][:3-len(tail)]
    return list(picks.values())[:24-len(tail)] + tail


class SearchQuotaError(ValueError):
    """A confirmed daily search limit, as opposed to a temporary outage."""


def _fetch(key, endpoint, **params):
    """Send credentials to the fixed HTTPS origin only. Never echo API bodies."""
    conn = http.client.HTTPSConnection("www.googleapis.com", timeout=12)
    try:
        conn.request("GET", "/youtube/v3/" + endpoint + "?" + urlencode(params),
                     headers={"X-Goog-Api-Key": key})
        response = conn.getresponse()
        raw = response.read(2_000_000)
        if response.status in (403, 429):
            if endpoint == "search" and re.search(
                rb'"reason"\s*:\s*"(?:quotaExceeded|dailyLimitExceeded)"', raw
            ):
                raise SearchQuotaError("오늘의 YouTube 검색 한도에 도달했습니다.")
            raise ValueError("YouTube 요청이 제한됐습니다. 일일 할당량과 API 키 권한을 확인해 주세요.")
        if response.status in (400, 401):
            raise ValueError("YouTube API 키와 검색 조건을 확인해 주세요.")
        if response.status != 200:
            raise ValueError("YouTube 검색에 실패했습니다. 잠시 뒤 다시 시도해 주세요.")
        items = json.loads(raw)["items"]
        if not isinstance(items, list):
            raise TypeError
        return items
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        raise ValueError("YouTube에 연결할 수 없습니다. 잠시 뒤 다시 시도해 주세요.") from None
    finally:
        conn.close()


def _seconds(duration):
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", duration)
    if not match:
        return 0
    return sum(int(n or 0) * factor for n, factor in zip(match.groups(), (86400, 3600, 60, 1)))


def youtube(key, query, order="relevance", days=7, longform=False, region="KR"):
    """Fetch one page. Video length is a proxy for Shorts, not a format flag."""
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", key.strip()):
        raise ValueError("관리자가 서버에 YouTube API 키를 등록해야 합니다.")
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 100:
        raise ValueError("검색어를 1~100자로 입력해 주세요.")
    if order not in ("relevance", "viewCount", "date"):
        raise ValueError("검색 정렬 기준을 확인해 주세요.")
    if not isinstance(region, str) or not re.fullmatch(r"[A-Z]{2}", region):
        raise ValueError("검색 국가를 선택해 주세요.")
    if days is not None and (type(days) is not int or not 0 <= days <= 3650):
        raise ValueError("검색 기간을 확인해 주세요.")
    key, query = key.strip(), query.strip()
    params = dict(part="snippet", q=query, type="video", order=order, maxResults=50,
                  regionCode=region, safeSearch="moderate",
                  videoDuration="any" if longform else "short")
    now = datetime.now(timezone.utc)
    if days:
        params["publishedAfter"] = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    matches = _fetch(key, "search", **params)
    ids = [item["id"]["videoId"] for item in matches if item.get("id", {}).get("videoId")]
    return video_details(key, ids, query, longform)


def video_details(key, ids, query="", longform=False):
    """Look up a curated batch by its public IDs, without using search.list."""
    if not ids:
        return []
    if len(ids) > 50 or any(not VIDEO_ID.fullmatch(vid) for vid in ids):
        raise ValueError("동영상 ID를 확인해 주세요.")
    now = datetime.now(timezone.utc)
    details = _fetch(key, "videos", id=",".join(ids), part="snippet,statistics,contentDetails")
    videos = {item["id"]: item for item in details}
    cids = {item["snippet"]["channelId"] for item in details if item.get("snippet", {}).get("channelId")}
    channels = {}
    if cids:
        info = _fetch(key, "channels", id=",".join(sorted(cids)), part="snippet,statistics")
        channels = {item["id"]: item for item in info}
    stamp = now.astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for vid in dict.fromkeys(ids):
        item = videos.get(vid, {})
        seconds = _seconds(item.get("contentDetails", {}).get("duration", ""))
        if not VIDEO_ID.fullmatch(vid) or seconds <= 0 or (seconds > 180) != bool(longform):
            continue
        snip = item.get("snippet", {})
        stats = item.get("statistics") or {}
        cid = snip.get("channelId", "")
        channel = channels.get(cid, {})
        cstats = channel.get("statistics") or {}
        subs = cstats.get("subscriberCount")
        subscribers = None if cstats.get("hiddenSubscriberCount") else _count(subs)
        views = _count(stats.get("viewCount"))
        if views is None:
            continue
        rows.append([
            vid, snip.get("title", ""), snip.get("channelTitle", ""), views, seconds, stamp,
            stamp, views, query, subscribers, snip.get("publishedAt", ""),
            _count(stats.get("likeCount")), _count(stats.get("commentCount")),
            channel.get("snippet", {}).get("country", ""), cid,
        ])
    return rows
