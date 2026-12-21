"""Pick distinct short drama clips for the public home page."""
import re
import unicodedata

from shortdata import VIDEO_ID


# Public Shorts selected by title. Always retrieve current availability,
# statistics and duration from YouTube, even when search.list is exhausted.
FEATURES = {
    "yrbJ1jX9ir4": "굿파트너2",
    "Ln0bgWddUJc": "대왕의 꿈",
    "pSpReyCVXPs": "야인시대",
    "xJhQrWUXb8w": "미안하다 사랑한다",
    "8Q5fAblBR9g": "우주메리미",
    "9GIsJAiofoQ": "나의 아저씨",
    "x-HJfX6M0C4": "문무",
    "ECHWDTINFxU": "백일의 거짓말",
    "A1SQSST9zY4": "어느 날 우리 집 현관으로 멸망이 들어왔다",
}


_DRAMA = re.compile(r"드라마(?!틱)|k[- ]?drama|한국드라마|웹드|사극|월화극|주말극|일일극|수목극", re.I)
_EXCLUDE = re.compile(
    r"영화|영화관|무비|movie|애니메이션|(?:^|[^a-z])ost(?:$|[^a-z])|주제곡|노래방|뮤직비디오|"
    r"직캠|댄스챌린지|에스파|aespa|브이로그|드라마추천|예고편|드라마순위|스포츠|홈런|축구|야구", re.I)
_CLIP = re.compile(r"명장면|명대사|하이라이트|엔딩|본방송|[0-9]+[회화]|ep\.?\s*\d+", re.I)
_SHORT = re.compile(r"#(?:shorts?|쇼츠|숏츠)\b", re.I)
_LABEL = re.compile(r"[\[<〈《【]([^\]>〉》】]{2,36})[\]>〉》】]|#([\w가-힣]+)")
_COMMON = re.compile(
    r"드라마|쇼츠|숏츠|short|drama|명장면|명대사|하이라이트|핫클립|다시보기|"
    r"방송|몰아보기|넷플릭스|netflix|디즈니|티빙|쿠팡플레이|로맨스|사이다|"
    r"^(?:sbs|mbc|jtbc|kbs|tvn|ena|ott|한국|배우|추천|연기|감동|코미디|웹드|사극|클립|인기|엔딩|예능|korea|ep\d*)\d*$")


def _key(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def _candidate(row, targeted):
    if (len(row) != 15 or not 1 <= row[4] <= 180 or not VIDEO_ID.fullmatch(row[0])
            or not row[1].strip() or not (row[2] or row[14])):
        return None
    title = row[1]
    known = FEATURES.get(row[0])
    if known and _key(known) in _key(title):
        return 10, {_key(known)}
    explicit = bool(_DRAMA.search(title))
    if (not targeted and not explicit) or _EXCLUDE.search(title):
        return None
    clip = bool(_CLIP.search(title))
    drama_channel = bool(re.search("드라마|drama", row[2], re.I))
    # The collection keyword is neither a genre label nor suitable public text.
    if not explicit and not (drama_channel or clip):
        return None
    labels = set()
    for bracket, hashtag in _LABEL.findall(title):
        label = _key(re.split(r"\s*(?:\d+[회화]|ep\.?\s*\d+|[|｜])", bracket or hashtag, flags=re.I)[0])
        if len(label) >= 2 and not _COMMON.search(label) and not label.isdigit():
            labels.add(label)
    score = 4 * explicit + 2 * clip + 2 * bool(labels) + drama_channel + bool(_SHORT.search(title))
    return score, labels


def pick(dedicated, catalog, limit=12, *, reserve=()):
    """Preserve YouTube order within each confidence band, then use catalog titles."""
    picks, videos, channels, shows, titles = [], set(), set(), set(), set()
    if limit <= 0:
        return picks
    for rows, targeted in ((dedicated, True), (reserve, True), (catalog, False)):
        candidates = []
        for row in rows:
            match = _candidate(row, targeted)
            if match:
                candidates.append((*match, row))
        for _, labels, row in sorted(candidates, key=lambda item: -item[0]):
            title = _key(row[1])
            channel = row[14] or _key(row[2])
            if row[0] in videos or channel in channels or title in titles or shows.intersection(labels):
                continue
            videos.add(row[0])
            channels.add(channel)
            titles.add(title)
            shows.update(labels)
            picks.append([*row[:8], "", *row[9:]])
            if len(picks) == limit:
                return picks
    return picks
