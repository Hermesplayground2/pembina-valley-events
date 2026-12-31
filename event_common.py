"""Shared helpers for the Pembina Valley events pipeline.

Stdlib only, so the daily job on Viktor's PC can keep running the same
fetch scripts without installing new packages.
"""
from __future__ import annotations

import datetime
import html as html_mod
import json
import re
import ssl
import time
import urllib.error
import urllib.request
from typing import Any, Iterable

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

DROP_TERMS = [
    "pride",
    "bingo",
    "farmers market",
    "council meeting",
]

# Towns that belong on this calendar. Nearby villages are included so a
# Miami or Neubergthal venue is kept; Winnipeg and Steinbach are not.
REGION_TOWNS = [
    "Winkler",
    "Morden",
    "Altona",
    "Carman",
    "Plum Coulee",
    "Miami",
    "Manitou",
    "Gretna",
    "Rosenort",
    "Roland",
    "Morris",
    "Rosenfeld",
    "Neubergthal",
    "Schanzenfeld",
    "Horndean",
    "Lowe Farm",
    "Kane",
    "Darlingford",
    "Thornhill",
    "Crystal City",
    "Pilot Mound",
    "Somerset",
    "Swan Lake",
    "La Riviere",
    "Notre Dame de Lourdes",
    "St. Claude",
    "Elm Creek",
    "Sperling",
    "Homewood",
    "Roseisle",
    "Altamont",
    "Snowflake",
    "Gnadenthal",
    "Blumenort",
    "Reinland",
    "Chortitz",
    "Osterwick",
    "Rosetown",
    "Blumenfeld",
    "Friedensruh",
]

OUTSIDE_TOWNS = [
    "Winnipeg",
    "Steinbach",
    "Brandon",
    "Portage la Prairie",
    "Portage La Prairie",
    "Selkirk",
    "Dauphin",
    "Virden",
    "Neepawa",
    "Niverville",
    "Ste. Anne",
    "Steinbach",
    "Thompson",
    "Kenora",
    "Grand Forks",
]

_TOWN_PATTERNS = [
    (town, re.compile(rf"\b{re.escape(town)}\b", re.I))
    for town in sorted(REGION_TOWNS, key=len, reverse=True)
]
_OUTSIDE_PATTERNS = [
    (town, re.compile(rf"\b{re.escape(town)}\b", re.I))
    for town in sorted(set(OUTSIDE_TOWNS), key=len, reverse=True)
]

_CTX = ssl.create_default_context()


def site_today() -> datetime.date:
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("America/Winnipeg")).date()
    except Exception:
        utc = datetime.datetime.now(datetime.timezone.utc)
        y = utc.year
        mar = datetime.datetime(y, 3, 8, tzinfo=datetime.timezone.utc)
        mar += datetime.timedelta(days=(6 - mar.weekday()) % 7)
        nov = datetime.datetime(y, 11, 1, tzinfo=datetime.timezone.utc)
        nov += datetime.timedelta(days=(6 - nov.weekday()) % 7)
        offset = -5 if mar <= utc < nov else -6
        return (utc + datetime.timedelta(hours=offset)).date()


def manitoba_from_utc(when: datetime.datetime) -> datetime.datetime:
    """Convert an aware UTC datetime to Pembina Valley local time."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        local = when.astimezone(ZoneInfo("America/Winnipeg"))
        # Some environments ship a Winnipeg zone that stays on UTC-5 in winter.
        january = datetime.datetime(when.year, 1, 15, 18, tzinfo=datetime.timezone.utc)
        probe = january.astimezone(ZoneInfo("America/Winnipeg"))
        if probe.utcoffset() == datetime.timedelta(hours=-5) and when.month in (11, 12, 1, 2, 3):
            return when.astimezone(datetime.timezone(datetime.timedelta(hours=-6)))
        return local
    except Exception:
        utc = when.astimezone(datetime.timezone.utc)
        y = utc.year
        mar = datetime.datetime(y, 3, 8, tzinfo=datetime.timezone.utc)
        mar += datetime.timedelta(days=(6 - mar.weekday()) % 7)
        nov = datetime.datetime(y, 11, 1, tzinfo=datetime.timezone.utc)
        nov += datetime.timedelta(days=(6 - nov.weekday()) % 7)
        offset = -5 if mar <= utc < nov else -6
        return utc + datetime.timedelta(hours=offset)


def window_end(days: int = 60, today: datetime.date | None = None) -> datetime.date:
    return (today or site_today()) + datetime.timedelta(days=days)


def in_window(day: datetime.date, days: int = 60, today: datetime.date | None = None) -> bool:
    today = today or site_today()
    return today <= day <= window_end(days, today)


def unescape(text: str) -> str:
    previous = None
    text = html_mod.unescape(text or "")
    while text != previous:
        previous = text
        text = html_mod.unescape(text)
    return text


def clean_text(text: str) -> str:
    text = unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def fetch(
    url: str,
    timeout: int = 45,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    retries: int = 2,
) -> str:
    hdrs = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
        "Accept-Language": "en-CA,en-US;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",
    }
    if data is None:
        hdrs.update({
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        })
    if headers:
        hdrs.update(headers)
    last_exc: Exception | None = None
    delay = 1.0
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as resp:
                raw = resp.read()
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                return raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (403, 429, 500, 502, 503) and attempt < retries:
                time.sleep(delay)
                delay = min(delay * 3, 20)
                continue
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(delay)
                delay = min(delay * 2, 12)
                continue
            raise
    raise last_exc or RuntimeError(f"fetch failed: {url}")


def fetch_json(url: str, **kwargs: Any) -> Any:
    return json.loads(fetch(url, **kwargs))


def post_json(url: str, payload: dict[str, Any], timeout: int = 45) -> Any:
    raw = fetch(
        url,
        timeout=timeout,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json;charset=utf-8",
        },
    )
    return json.loads(raw)


def parse_iso_date(value: str) -> datetime.date | None:
    text = (value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    # Altona/Carman also emit 1/01/2027 or 2027/01/04
    m = re.match(r"(\d{1,4})[/-](\d{1,2})[/-](\d{1,4})", text)
    if not m:
        return None
    a, b, c = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    try:
        if a > 31:
            return datetime.date(a, b, c)
        if c > 31:
            return datetime.date(c, a, b)
    except ValueError:
        return None
    return None


def format_clock(hour24: int, minute: int) -> str:
    meridiem = "PM" if hour24 >= 12 else "AM"
    hour = hour24 % 12 or 12
    return f"{hour}:{minute:02d} {meridiem}"


def parse_clock(text: str) -> str:
    raw = clean_text(text)
    if not raw:
        return ""
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(AM|PM|am|pm)", raw)
    if m:
        hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        meridiem = m.group(3).upper()
        if meridiem == "PM" and hour < 12:
            hour += 12
        if meridiem == "AM" and hour == 12:
            hour = 0
        return format_clock(hour, minute)
    m = re.search(r"\b(\d{1,2}):(\d{2})(?::\d{2})?\b", raw)
    if m:
        return format_clock(int(m.group(1)), int(m.group(2)))
    return ""


def clock_minutes(text: str) -> int | None:
    clock = parse_clock(text)
    if not clock:
        return None
    m = re.match(r"(\d{1,2}):(\d{2}) (AM|PM)", clock)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2))
    if m.group(3) == "PM" and hour < 12:
        hour += 12
    if m.group(3) == "AM" and hour == 12:
        hour = 0
    return hour * 60 + minute


def combine_time(clock: str, venue: str) -> str:
    bits = [b for b in (clock.strip(), venue.strip()) if b]
    return " · ".join(bits)


def infer_town(*parts: Any) -> str:
    """Return the first region town found, preferring earlier arguments.

    Venue fields are passed before titles and descriptions so a Manitou
    show whose write-up mentions Winkler stays in Manitou.
    """
    for part in parts:
        blob = str(part or "")
        if not blob:
            continue
        found: list[tuple[int, str]] = []
        for town, pattern in _TOWN_PATTERNS:
            match = pattern.search(blob)
            if match:
                found.append((match.start(), town))
        if found:
            found.sort()
            return found[-1][1]
    return ""


def outside_town(*parts: Any) -> str:
    blob = " ".join(str(p) for p in parts if p)
    for town, pattern in _OUTSIDE_PATTERNS:
        if pattern.search(blob):
            return town
    return ""


def infer_category(event: dict[str, Any]) -> str:
    existing = str(event.get("category") or "").strip().lower()
    blob = " ".join(
        str(event.get(k) or "")
        for k in ("title", "description", "time", "location", "source")
    ).lower()
    rules = [
        ("sports", r"\b(hockey|skat(?:e|ing)|shinny|pickleball|curling|soccer|basketball|volleyball|tournament|flyers|ringette|swim)\b"),
        ("family", r"\b(kids?|youth|family|storytime|story time|tots?|preschool|children|lego|nerf)\b"),
        ("music", r"\b(concert|music|choir|band|gospel show|home routes|opera)\b"),
        ("arts", r"\b(art|pottery|paint|sketch|theatre|theater|gallery|craft|museum)\b"),
        ("faith", r"\b(worship|church|prayer|bible|parish|mass)\b"),
        ("fundraiser", r"\b(fundrais(?:er|ing)|benefit dinner|charity)\b"),
        ("education", r"\b(workshop|class|course|lecture|seminar|club)\b"),
    ]
    for category, pattern in rules:
        if re.search(pattern, blob):
            return category
    if existing in {"community", "family", "sports", "music", "arts", "faith", "fundraiser", "education", "music_art"}:
        return "arts" if existing == "music_art" else existing
    return "community"


def should_keep(event: dict[str, Any]) -> bool:
    combined = f"{event.get('title') or ''} {event.get('description') or ''}".lower()
    for term in DROP_TERMS:
        if term in combined:
            return False
    return True


def is_notice(title: str) -> bool:
    text = (title or "").lower()
    needles = [
        "offices closed",
        "office closed",
        "offices close",
        "holiday hours",
        "garbage",
        "recycling",
        "utility bill",
        "all branches are closed",
        "closing early",
        "no classes",
        "schools closed",
        "arena closed",
        "closed for maintenance",
        "weekly maintenance",
    ]
    return any(n in text for n in needles)


def in_region(event: dict[str, Any]) -> bool:
    """Keep Pembina Valley events. Drop listings whose venue is elsewhere."""
    town = str(event.get("town") or "") or infer_town(
        event.get("location"), event.get("time"), event.get("title"), event.get("description")
    )
    if town:
        return town in REGION_TOWNS
    outside = outside_town(event.get("location"), event.get("time"), event.get("title"))
    if outside:
        # Away games and Winnipeg/Steinbach venues are outside the region.
        return False
    source = str(event.get("source") or "").lower()
    local_sources = (
        "pembinavalleyonline",
        "gwevents",
        "south central",
        "winkler",
        "altona",
        "carman",
        "morden",
        "morris",
        "rhineland",
        "plum",
        "library",
        "local_curation",
        "flyers",
        "arts",
        "concert hall",
        "golden prairie",
        "pembina hills",
        "eventbrite",
    )
    return any(token in source for token in local_sources)


_TITLE_PREFIX = re.compile(
    r"^(?:winkler|morden|altona|carman|miami|manitou|plum coulee|morris|gretna)\s*[-–:]\s*",
    re.I,
)
_TITLE_SUFFIX = re.compile(
    r"\s+(?:at|@)\s+(?:the\s+)?(?:winkler |morden |altona )?(?:library|wac|arts(?:\s*\+\s*|\s+and\s+)culture(?: centre| center)?)\s*$",
    re.I,
)


def normalize_title(title: str) -> str:
    text = clean_text(title).lower()
    text = text.replace("&", " and ").replace("'", "")
    text = _TITLE_PREFIX.sub("", text)
    text = _TITLE_SUFFIX.sub("", text)
    text = text.replace(" and ", " ")
    text = re.sub(r"\bat the winkler library\b", "", text)
    text = re.sub(r"\bat winkler library\b", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def richness(event: dict[str, Any]) -> tuple[int, int, int, int]:
    desc = str(event.get("description") or "")
    loc = str(event.get("location") or "")
    time_s = str(event.get("time") or "")
    link = str(event.get("link") or "")
    return (
        1 if loc or "·" in time_s else 0,
        len(desc),
        1 if link and link != "#" else 0,
        len(str(event.get("title") or "")),
    )


def _same_slot(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("date") != b.get("date"):
        return False
    ta, tb = normalize_title(a.get("title") or ""), normalize_title(b.get("title") or "")
    if not ta or not tb:
        return False
    titles_match = ta == tb or ta in tb or tb in ta
    if not titles_match:
        # Token overlap for near-duplicates such as Junior DnD titles.
        sa, sb = set(ta.split()), set(tb.split())
        if len(sa & sb) < 2 or len(sa & sb) < min(len(sa), len(sb)) * 0.6:
            return False
    town_a = str(a.get("town") or infer_town(a.get("location"), a.get("time"), a.get("title")))
    town_b = str(b.get("town") or infer_town(b.get("location"), b.get("time"), b.get("title")))
    if town_a and town_b and town_a != town_b:
        return False
    ma, mb = clock_minutes(a.get("time") or ""), clock_minutes(b.get("time") or "")
    if ma is not None and mb is not None and abs(ma - mb) > 20:
        return False
    return True


def dedupe_events(events: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Collapse cross-source duplicates. Keep the richer record."""
    kept: list[dict[str, Any]] = []
    dropped = 0
    for event in events:
        match_idx = None
        for i, existing in enumerate(kept):
            if event.get("id") and event.get("id") == existing.get("id") and event.get("date") == existing.get("date"):
                match_idx = i
                break
            if _same_slot(event, existing):
                match_idx = i
                break
        if match_idx is None:
            kept.append(event)
            continue
        dropped += 1
        if richness(event) > richness(kept[match_idx]):
            # Keep the richer record but preserve a useful town/category.
            winner = dict(event)
            loser = kept[match_idx]
        else:
            winner = dict(kept[match_idx])
            loser = event
        for key in ("town", "category", "location", "description", "link"):
            if not winner.get(key) and loser.get(key):
                winner[key] = loser[key]
        kept[match_idx] = winner
    kept.sort(key=lambda e: (e.get("date") or "", e.get("time") or "", e.get("title") or ""))
    return kept, dropped


def enrich_event(event: dict[str, Any]) -> dict[str, Any]:
    ev = dict(event)
    inferred = infer_town(
        ev.get("location"), ev.get("time"), ev.get("title"), ev.get("description")
    )
    town = inferred or str(ev.get("town") or "")
    if town:
        ev["town"] = town
        if not ev.get("location"):
            ev["location"] = town
        time_s = str(ev.get("time") or "")
        location = str(ev.get("location") or "")
        # Drop a trailing town that disagrees with the venue town.
        trail = re.search(r"\s*·\s*([^·]+)\s*$", time_s)
        if trail:
            trailing = trail.group(1).strip()
            if trailing in REGION_TOWNS and trailing != town:
                time_s = time_s[: trail.start()].rstrip()
                ev["time"] = time_s
        venue_blob = f"{time_s} {location}"
        if town.lower() not in venue_blob.lower():
            ev["time"] = combine_time(time_s, town) if time_s else town
    ev["category"] = infer_category(ev)
    ev.setdefault("description", ev.get("description") or "")
    ev.setdefault("link", ev.get("link") or "")
    ev.setdefault("source", ev.get("source") or "")
    return ev


def finalize_events(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stats = {
        "input": len(events),
        "dropped_filter": 0,
        "dropped_region": 0,
        "dropped_notice": 0,
        "dropped_window": 0,
        "deduped": 0,
    }
    today = site_today()
    end = window_end(60, today)
    kept: list[dict[str, Any]] = []
    for raw in events:
        ev = enrich_event(raw)
        title = str(ev.get("title") or "").strip()
        date_s = str(ev.get("date") or "")
        if not title or not date_s:
            stats["dropped_window"] += 1
            continue
        try:
            day = datetime.date.fromisoformat(date_s)
        except ValueError:
            stats["dropped_window"] += 1
            continue
        if day < today or day > end:
            stats["dropped_window"] += 1
            continue
        if is_notice(title):
            stats["dropped_notice"] += 1
            continue
        if not should_keep(ev):
            stats["dropped_filter"] += 1
            continue
        if not in_region(ev):
            stats["dropped_region"] += 1
            continue
        kept.append(ev)
    kept, dropped = dedupe_events(kept)
    stats["deduped"] = dropped
    stats["output"] = len(kept)
    return kept, stats


def is_bot_challenge(html: str) -> bool:
    """Detect JS/WAF interstitial challenge pages that return HTTP 200."""
    if not html:
        return False
    head = html[:4000].lower()
    markers = (
        "<title>one moment, please...</title>",
        "<title>just a moment...</title>",
        "cf-browser-verification",
        "checking your browser before accessing",
        "enable javascript and cookies to continue",
    )
    return any(m in head for m in markers)
