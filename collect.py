"""Hourly YouTube discovery and statistics refresh for 숏파. Timestamps are UTC."""
import csv
import json
import os
import random
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from shortdata import METADATA, VIDEO_ID, _fetch, _seconds

BASE = ("timestamp", "keyword", "video_id", "title", "channel_title", "view_count", "duration_sec")
HEADER = BASE + METADATA
SHOPPING = ("장원영 추천템", "안유진 추천템", "카리나 추천템", "다이소 꿀템", "올리브영 추천")
TOPICS = (
    "반려동물 강아지 고양이", "쇼핑 추천템", "뷰티 메이크업", "연예인 예능", "영화 드라마 리뷰",
    "음악 댄스", "스포츠 하이라이트", "게임", "생활 꿀팁 노하우", "일상 브이로그", "코미디 밈",
    "뉴스 이슈", "교육 영어", "여행 맛집", "자동차 신차", "과학 기술", "요리 레시피",
    "재테크 부동산", "동기부여 명언", "건강 운동", "AI 디지털", "공항 패션", "아이돌 엔터테인먼트",
)
LIMIT = 80
WATCH_LIMIT = 20  # Keep the combined cap within two channel requests.


def history(path, *, now=None, due=None):
    latest = {}
    if not path.exists():
        return latest
    if due is not None:
        earliest = (now - timedelta(hours=26)).strftime("%Y-%m-%d %H:%M:%S")
        latest_start = (now - timedelta(hours=22)).strftime("%Y-%m-%d %H:%M:%S")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        if tuple(next(reader, ())) not in (BASE, HEADER):
            raise ValueError("기존 CSV 형식이 다릅니다. 원본을 유지합니다.")
        for row in reader:
            if not row:
                continue
            if len(row) not in (len(BASE), len(HEADER)):
                raise ValueError(f"CSV {reader.line_num}행 형식이 다릅니다. 원본을 유지합니다.")
            stamp, word, vid, _, _, views, seconds = row[:7]
            if not VIDEO_ID.fullmatch(vid):
                continue
            if (due is not None and earliest <= stamp <= latest_start
                    and seconds.isdecimal() and 0 < int(seconds) <= 180):
                due.add(vid)
            if vid not in latest or stamp > latest[vid][0]:
                latest[vid] = (stamp, word, int(views) if views.isdecimal() else 0)
    return latest


def extend(path, new_rows):
    # Only replace the original after the entire new CSV has been written successfully.
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                         dir=path.parent, delete=False) as target:
            tmp = Path(target.name)
            writer = csv.writer(target)
            writer.writerow(HEADER)
            if path.exists():
                with path.open(encoding="utf-8-sig", newline="") as original:
                    reader = csv.reader(original, strict=True)
                    next(reader)
                    for row in reader:
                        writer.writerow(row + [""] * len(METADATA) if len(row) == len(BASE) else row)
            writer.writerows(new_rows)
            target.flush()
            os.fsync(target.fileno())
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def tracked(latest, now):
    """Rotate through popular, newly observed, and older videos for repeat measurements."""
    rng = random.Random(now.strftime("%Y%m%d%H"))
    week = (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    recent = [v for v in latest if latest[v][0] >= week]
    popular = sorted(recent, key=lambda v: latest[v][2], reverse=True)[:120]
    ids = rng.sample(popular, min(15, len(popular)))
    fresh = sorted(recent, key=lambda v: latest[v][0], reverse=True)[:150]
    ids.extend(rng.sample(fresh, min(20, len(fresh))))
    others = list(latest)
    rng.shuffle(others)
    return list(dict.fromkeys(ids + others))[:100]


def _short_ids(root):
    """Reuse existing public format checks without spending a search request."""
    try:
        formats = json.loads((root / "channel_stats.json").read_text(encoding="utf8"))["formats"]
        return {vid for vid, item in formats.items()
                if isinstance(item, list) and len(item) >= 2 and item[1] == "short"}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return set()


def _watchlist(latest, due, verified):
    # Keep a stable core across runs, plus slots for videos measured about a
    # day ago. Newly discovered candidates may not have a format check yet.
    confirmed = latest.keys() & verified
    ranked = sorted(confirmed, key=lambda v: (latest[v][2], v), reverse=True)
    core = ranked[:12]
    ready = sorted((latest.keys() & due) - set(core),
                   key=lambda v: (v in confirmed, latest[v][2], v), reverse=True)
    return list(dict.fromkeys(core + ready + ranked))[:WATCH_LIMIT]


def _utc(now):
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)


def collect_archive(root=".", now=None, key=None):
    """Keep the original archive through 2026, then start one file per UTC month."""
    root = Path(root)
    now = _utc(now)
    baseline = root / "shorts_history.csv"
    verified = _short_ids(root)
    if now.year < 2027:
        return collect_shorts(baseline, now, key, verified=verified)
    folder = root / "history"
    folder.mkdir(parents=True, exist_ok=True)
    current = folder / now.strftime("shorts_%Y-%m.csv")
    # Bound hourly reads, while retaining every older file for the app's archive.
    previous = sorted(p for p in folder.glob("shorts_[0-9][0-9][0-9][0-9]-[0-9][0-9].csv")
                      if p.name < current.name)
    return collect_shorts(current, now, key, previous=[baseline, *previous[-2:]], verified=verified)


def collect_shorts(path="shorts_history.csv", now=None, key=None, *, previous=(), verified=()):
    now = _utc(now)
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    key = (key or os.getenv("YOUTUBE_API_KEY", "")).strip()
    if not key:
        raise ValueError("GitHub Actions의 YOUTUBE_API_KEY를 확인해 주세요.")
    path = Path(path)
    due = set()
    latest = history(path, now=now, due=due)
    if any(row[0][:13] == stamp[:13] for row in latest.values()):
        print("이번 UTC 시간대 수집이 이미 완료됐습니다.")
        return 0
    for archive in previous:
        for vid, stats in history(archive, now=now, due=due).items():
            if vid not in latest or stats[0] > latest[vid][0]:
                latest[vid] = stats
    hour = int(now.timestamp()) // 3600
    # Two search requests per scheduled run. Quota is shared with manual searches.
    searches = (
        (SHOPPING[hour % len(SHOPPING)], "relevance", False),
        (TOPICS[hour % len(TOPICS)], "date", hour % 5 == 0),
    )
    targets = {}
    for word, order, longform in searches:
        try:
            items = _fetch(key, "search", part="snippet", type="video", q=word, order=order,
                           maxResults=15, regionCode="KR", relevanceLanguage="ko", safeSearch="moderate",
                           videoDuration="medium" if longform else "short",
                           publishedAfter=(now - timedelta(days=30 if order == "relevance" else 7))
                           .strftime("%Y-%m-%dT%H:%M:%SZ"))
        except ValueError:
            print("::warning::검색 실패. 기존 영상의 통계 갱신을 계속합니다.")
            continue
        for item in items:
            vid = item.get("id", {}).get("videoId", "")
            if VIDEO_ID.fullmatch(vid):
                targets.setdefault(vid, (word, longform))
    watch = _watchlist(latest, due, verified)
    for vid in watch + tracked(latest, now):
        targets.setdefault(vid, (latest[vid][1], None))

    def details(ids, endpoint, part):
        for start in range(0, len(ids), 50):
            try:
                yield from _fetch(key, endpoint, part=part, id=",".join(ids[start:start + 50]))
            except ValueError:
                print(f"::warning::{endpoint} 일부 항목을 가져오지 못했습니다.")

    selected = {}
    for item in details(list(targets), "videos", "snippet,statistics,contentDetails"):
        vid = item.get("id")
        if vid not in targets or vid in selected:
            continue
        word, longform = targets[vid]
        snippet, stats = item.get("snippet", {}), item.get("statistics", {})
        seconds = _seconds(item.get("contentDetails", {}).get("duration", ""))
        if seconds <= 0 or (longform is not None and (seconds > 180) != longform):
            continue
        if not str(stats.get("viewCount", "")).isdecimal() or not snippet.get("channelId"):
            continue
        selected[vid] = (word, seconds, snippet, stats)
        if len(selected) == LIMIT + len(watch):
            break
    if not selected:
        raise RuntimeError("저장할 영상이 없습니다. API 권한과 할당량을 확인해 주세요. 기존 CSV는 유지됩니다.")
    channel_ids = sorted({s[2]["channelId"] for s in selected.values()})
    channels = {c["id"]: c for c in details(channel_ids, "channels", "snippet,statistics")}
    new_rows = []
    for vid, (word, seconds, snip, stats) in selected.items():
        cid = snip["channelId"]
        channel = channels.get(cid, {})
        counts = channel.get("statistics", {})
        subs = "" if counts.get("hiddenSubscriberCount") else counts.get("subscriberCount", "")
        new_rows.append([
            stamp, word, vid, snip["title"], snip["channelTitle"], stats["viewCount"], seconds,
            snip.get("publishedAt", ""), subs, stats.get("likeCount", ""), stats.get("commentCount", ""),
            channel.get("snippet", {}).get("country", ""), cid,
        ])
    extend(path, new_rows)
    added = len(selected.keys() - latest.keys())
    print(f"UTC {stamp} | {path.name} | 신규 영상 {added}개, 기존 영상 갱신 {len(selected)-added}개")
    return len(new_rows)


if __name__ == "__main__":
    collect_archive()
