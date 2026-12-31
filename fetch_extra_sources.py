"""Extra event sources for pembinaevents.ca.

The main crawler (fetch_events.py) reads pembinavalleyonline.com. This module
adds other public calendars in the Pembina Valley. Every source is isolated:
a failure or an empty feed is logged and skipped so the rest of the crawl
still publishes.
"""
from __future__ import annotations

import datetime as _dt
import html as _html
import http.cookiejar
import json
import re
import urllib.request
from typing import Any, Callable
from urllib.parse import urljoin

from event_common import (
    clean_text,
    combine_time,
    fetch,
    fetch_json,
    format_clock,
    infer_town,
    in_window,
    is_bot_challenge,
    parse_clock,
    parse_iso_date,
    post_json,
    site_today,
    window_end,
)

SCRL_API = (
    "https://scrl.mb.libraries.coop/wp-json/tribe/events/v1/events"
    "?per_page=50&start_date={start}&end_date={end}&page={page}"
)
SCRL_ICAL = "https://scrl.mb.libraries.coop/?post_type=tribe_events&ical=1&eventDisplay=list"
WINKLER_ARTS_EVENTS = "https://winklerarts.com/events/"
WINKLER_ARTS_UPCOMING = "https://winklerarts.com/upcoming-events/"
FLYERS_FEED = (
    "https://lscluster.hockeytech.com/feed/index.php?feed=statviewfeed"
    "&season=latest&key=f894c324fe5fd8f0&client_code=mjhl&site_id=4"
    "&lang=en&view=schedule&pageName=schedule"
)
FLYERS_SOURCE = "Winkler Flyers"
FLYERS_LINK = "https://www.winklerflyers.com/game-center/?game_id="
SCRL_SOURCE = "South Central Regional Library"
EMMC_API = (
    "https://winkleremmc.com/wp-json/tribe/events/v1/events"
    "?per_page=50&start_date={start}&end_date={end}&page={page}"
)
ALTONA_MONTH = (
    "https://altona.ca/admin/dm/Item/GetMonth/"
    "?sectionId=DF86F640-1603-4D17-AD84-9A2B7779C7BB&Year={year}&Month={month}&IsPublic=true"
)
CARMAN_MONTH = (
    "https://carmandufferin.com/admin/dm/Item/GetMonth/"
    "?sectionId=640102C6-3CE2-41E4-B6D1-2D15993CBAFB&Year={year}&Month={month}&IsPublic=true"
)
WINKLER_CITY_EVENTS = (
    "https://cityofwinkler.ca/Home/GetEvents"
    "?setMonth={month}&setYear={year}"
    "&calendars=69e54555-3d35-4d6e-a3fa-4259945e4b9a,34471abd-fdab-4327-9551-5c30a666de3a,61f6693c-d41e-438a-bc45-ebec6a74e2ad"
    "&filter=&isEnglish=true"
)
RHINELAND_EVENTS = (
    "https://www.rmofrhineland.com/Home/GetEvents"
    "?setMonth={month}&setYear={year}"
    "&calendars=9dcc7851-1245-4bbb-878b-a924f0ac9d57,69e54555-3d35-4d6e-a3fa-4259945e4b9a,"
    "34471abd-fdab-4327-9551-5c30a666de3a,9f50e40a-4de9-4869-b237-dca3cec8da1a,"
    "8c541d7f-95a9-43ee-b233-17157912e8c1,ed5ccd8a-a551-41c6-9ccf-5d3480059451"
    "&filter=&isEnglish=true"
)

_MONTH_NUM = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}
_WEEKDAY = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

SOURCE_COUNTS: dict[str, int] = {}
SOURCE_STATUS: dict[str, str] = {}


def log(msg: str) -> None:
    print(f"[fetch_extra_sources] {msg}", flush=True)


def _months_in_window() -> list[tuple[int, int]]:
    today = site_today()
    end = window_end()
    months: list[tuple[int, int]] = []
    cursor = _dt.date(today.year, today.month, 1)
    while cursor <= end:
        months.append((cursor.year, cursor.month))
        if cursor.month == 12:
            cursor = _dt.date(cursor.year + 1, 1, 1)
        else:
            cursor = _dt.date(cursor.year, cursor.month + 1, 1)
    return months


def _keep_day(day: _dt.date | None) -> bool:
    return bool(day and in_window(day))


def _event(
    *,
    id: str,
    title: str,
    date: str,
    time: str = "",
    link: str = "",
    source: str = "",
    description: str = "",
    location: str = "",
    town: str = "",
    category: str = "",
) -> dict[str, Any]:
    title = clean_text(title)
    location = clean_text(location)
    town = town or infer_town(location, title, time)
    clock = time
    if location and location.lower() not in (time or "").lower():
        clock = combine_time(time, location)
    elif town and town.lower() not in (clock or "").lower():
        clock = combine_time(clock, town)
    ev = {
        "id": id,
        "title": title,
        "time": clock,
        "date": date,
        "link": link,
        "source": source,
        "description": clean_text(description),
    }
    if location:
        ev["location"] = location
    if town:
        ev["town"] = town
    if category:
        ev["category"] = category
    return ev


# ---------------------------------------------------------------------------
# Existing sources
# ---------------------------------------------------------------------------

def _scrl_from_api() -> list[dict[str, Any]]:
    today = site_today()
    end = window_end()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Month windows beat the default 30-event cap on the unfiltered feed.
    cursor = _dt.date(today.year, today.month, 1)
    while cursor <= end:
        if cursor.month == 12:
            nxt = _dt.date(cursor.year + 1, 1, 1)
        else:
            nxt = _dt.date(cursor.year, cursor.month + 1, 1)
        start = max(today, cursor)
        stop = min(end, nxt - _dt.timedelta(days=1))
        page = 1
        while page <= 5:
            url = SCRL_API.format(start=start.isoformat(), end=stop.isoformat(), page=page)
            data = fetch_json(url)
            events = data.get("events") or []
            if not events:
                break
            for item in events:
                eid = str(item.get("id") or "")
                start_s = str(item.get("start_date") or "")
                day = parse_iso_date(start_s[:10])
                if not _keep_day(day) or not eid or eid in seen:
                    continue
                seen.add(eid)
                venue = item.get("venue") or {}
                if isinstance(venue, list):
                    venue = venue[0] if venue else {}
                venue_name = clean_text(venue.get("venue") or "") if isinstance(venue, dict) else ""
                city = clean_text(venue.get("city") or "") if isinstance(venue, dict) else ""
                location = ", ".join(b for b in (venue_name, city) if b)
                clock = ""
                if " " in start_s:
                    clock = parse_clock(start_s.split(" ", 1)[1])
                out.append(_event(
                    id=f"scrl-{eid}",
                    title=item.get("title") or "",
                    date=day.isoformat(),
                    time=clock or ("All day" if item.get("all_day") else ""),
                    link=item.get("url") or "https://scrl.mb.libraries.coop/calendar/",
                    source=SCRL_SOURCE,
                    description=item.get("description") or item.get("excerpt") or "",
                    location=location,
                    town=city or infer_town(location, item.get("title") or ""),
                    category="community",
                ))
            if not data.get("next_rest_url"):
                break
            page += 1
        cursor = nxt
    out.sort(key=lambda e: (e["date"], e["time"]))
    return out


def _unescape_ics(text: str) -> str:
    return (
        (text or "")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\n", " ")
        .replace("\\N", " ")
        .replace("\\\\", "\\")
    )


def _scrl_from_ical() -> list[dict[str, Any]]:
    raw = re.sub(r"\r?\n[ \t]", "", fetch(SCRL_ICAL))
    out: list[dict[str, Any]] = []
    for block in raw.split("BEGIN:VEVENT")[1:]:
        block = block.split("END:VEVENT")[0]
        summary = re.search(r"^SUMMARY:(.*)$", block, re.M)
        start = re.search(r"^DTSTART[^:]*:(\d{8})(?:T(\d{2})(\d{2}))?", block, re.M)
        location = re.search(r"^LOCATION:(.*)$", block, re.M)
        url = re.search(r"^URL:(.*)$", block, re.M)
        uid = re.search(r"^UID:(.*)$", block, re.M)
        if not (summary and start):
            continue
        try:
            day = _dt.datetime.strptime(start.group(1), "%Y%m%d").date()
        except ValueError:
            continue
        if not _keep_day(day):
            continue
        clock = ""
        if start.group(2) and start.group(3):
            clock = format_clock(int(start.group(2)), int(start.group(3)))
        loc = clean_text(_unescape_ics(location.group(1) if location else ""))
        desc = ""
        if "DESCRIPTION:" in block:
            desc = clean_text(_unescape_ics(block.split("DESCRIPTION:", 1)[1].split("\n", 1)[0]))
        out.append(_event(
            id=f"scrl-{clean_text(uid.group(1) if uid else summary.group(1))}",
            title=_unescape_ics(summary.group(1)),
            date=day.isoformat(),
            time=clock or "All day",
            link=(url.group(1).strip() if url else "https://scrl.mb.libraries.coop/calendar/"),
            source=SCRL_SOURCE,
            description=desc,
            location=loc,
            category="community",
        ))
    out.sort(key=lambda e: (e["date"], e["time"]))
    return out


def scrl_events() -> list[dict[str, Any]]:
    try:
        events = _scrl_from_api()
        if events:
            return events
        log("SCRL API returned 0 — falling back to iCal")
    except Exception as exc:  # noqa: BLE001
        log(f"SCRL API failed: {exc!r} — falling back to iCal")
    return _scrl_from_ical()


def _parse_arts_archive(page: str) -> list[dict[str, Any]]:
    parts = re.split(
        r'<div class="mec-month-divider"[^>]*>\s*<h5[^>]*>([^<]+)</h5>', page
    )
    out: list[dict[str, Any]] = []
    for i in range(1, len(parts) - 1, 2):
        label = clean_text(parts[i])
        try:
            month = _dt.datetime.strptime(label, "%B %Y")
        except ValueError:
            continue
        section = parts[i + 1]
        for block in re.split(r'<article class="[^"]*mec-event-article', section)[1:]:
            head = re.search(
                r'<h3 class="mec-event-title">\s*<a[^>]*href="([^"]+)"[^>]*>([^<]+)</a>',
                block,
            )
            day = re.search(r'<span class="mec-start-date-label">([^<]+)</span>', block)
            start = re.search(r'<span class="mec-start-time">([^<]+)</span>', block)
            end = re.search(r'<span class="mec-end-time">([^<]+)</span>', block)
            if not (head and day):
                continue
            try:
                when = _dt.datetime.strptime(
                    f"{clean_text(day.group(1))} {month.year}", "%d %b %Y"
                ).date()
            except ValueError:
                continue
            if not _keep_day(when):
                continue
            clock = ""
            if start and end:
                clock = f"{clean_text(start.group(1))} - {clean_text(end.group(1))}"
            elif start:
                clock = clean_text(start.group(1))
            loc_m = re.search(r'mec-event-loc-place[^>]*>([^<]+)', block)
            # archive parser continues below
            location = clean_text(loc_m.group(1)) if loc_m else "Winkler Arts + Culture, Winkler"
            slug = head.group(1).rstrip("/").split("/")[-1]
            out.append(_event(
                id=f"winkler-arts-{slug}-{when.isoformat()}",
                title=head.group(2),
                date=when.isoformat(),
                time=clock,
                link=head.group(1),
                source="Winkler Arts + Culture",
                location=location if "winkler" in location.lower() else f"{location}, Winkler",
                town="Winkler",
                category="arts",
            ))
    return out


def _expand_range(start: _dt.date, end: _dt.date, weekday: int | None) -> list[_dt.date]:
    days: list[_dt.date] = []
    cursor = start
    while cursor <= end:
        if weekday is None or cursor.weekday() == weekday:
            if in_window(cursor):
                days.append(cursor)
        cursor += _dt.timedelta(days=1)
        if weekday is None:
            break
    return days


def _parse_arts_upcoming(page: str) -> list[dict[str, Any]]:
    parts = re.split(
        r'<div class="mec-month-divider"[^>]*>\s*<h5[^>]*>([^<]+)</h5>', page
    )
    out: list[dict[str, Any]] = []
    for i in range(1, len(parts) - 1, 2):
        label = clean_text(parts[i])
        try:
            month = _dt.datetime.strptime(label, "%B %Y")
        except ValueError:
            continue
        section = parts[i + 1]
        for block in re.split(r'<article class="[^"]*mec-event-article', section)[1:]:
            head = re.search(
                r'<h4 class="mec-event-title">\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                block,
                re.S,
            )
            dates = re.findall(
                r'<div class="mec-event-date[^"]*">\s*<span>(\d{1,2})</span>\s*([A-Za-z]{3})',
                block,
            )
            weekday_m = re.search(r'<span class="mec-day-wrapper">([^<]+)</span>', block)
            loc_m = re.search(r'<span class="mec-event-loc-place">([^<]+)</span>', block)
            if not (head and dates):
                continue
            try:
                start = _dt.datetime.strptime(
                    f"{dates[0][0]} {dates[0][1]} {month.year}", "%d %b %Y"
                ).date()
            except ValueError:
                continue
            end = start
            if len(dates) > 1:
                end_year = month.year if _MONTH_NUM.get(dates[1][1].title(), 1) >= start.month else month.year + 1
                try:
                    end = _dt.datetime.strptime(
                        f"{dates[1][0]} {dates[1][1]} {end_year}", "%d %b %Y"
                    ).date()
                except ValueError:
                    end = start
            weekday = None
            if weekday_m:
                weekday = _WEEKDAY.get(clean_text(weekday_m.group(1)).lower())
            location = clean_text(loc_m.group(1) if loc_m else "Winkler Arts + Culture")
            if "winkler" not in location.lower():
                location = f"{location}, Winkler"
            slug = head.group(1).rstrip("/").split("/")[-1]
            occurrences = _expand_range(start, end, weekday if end > start else None)
            if not occurrences and _keep_day(start):
                occurrences = [start]
            for when in occurrences:
                out.append(_event(
                    id=f"winkler-arts-{slug}-{when.isoformat()}",
                    title=head.group(2),
                    date=when.isoformat(),
                    time="",
                    link=head.group(1),
                    source="Winkler Arts + Culture",
                    location=location,
                    town="Winkler",
                    category="arts",
                ))
    return out


def winkler_arts_events() -> list[dict[str, Any]]:
    """Winkler Arts + Culture. Reads the upcoming list and later archive pages."""
    collected: list[dict[str, Any]] = []
    seen: dict[tuple[str, str], int] = {}

    def add_all(rows: list[dict[str, Any]]) -> None:
        for ev in rows:
            key = (ev["title"].lower(), ev["date"])
            if key in seen:
                prev = collected[seen[key]]
                if (not prev.get("time") or prev.get("time") == prev.get("location")) and ev.get("time"):
                    collected[seen[key]] = ev
                continue
            seen[key] = len(collected)
            collected.append(ev)

    fetched_ok = 0
    last_err = ""
    try:
        html_up = fetch(WINKLER_ARTS_UPCOMING)
        if is_bot_challenge(html_up):
            last_err = "bot challenge on upcoming page"
            log("Winkler Arts upcoming page returned bot challenge")
        else:
            fetched_ok += 1
            add_all(_parse_arts_upcoming(html_up))
    except Exception as exc:  # noqa: BLE001
        last_err = repr(exc)
        log(f"Winkler Arts upcoming page failed: {exc!r}")

    for page_no in range(1, 6):
        url = WINKLER_ARTS_EVENTS if page_no == 1 else f"{WINKLER_ARTS_EVENTS}page/{page_no}/"
        try:
            html = fetch(url)
        except Exception as exc:  # noqa: BLE001
            last_err = repr(exc)
            log(f"Winkler Arts archive page {page_no} failed: {exc!r}")
            break
        if is_bot_challenge(html):
            last_err = f"bot challenge on archive page {page_no}"
            log(f"Winkler Arts archive page {page_no} returned bot challenge")
            break
        fetched_ok += 1
        rows = _parse_arts_archive(html)
        if not rows and page_no > 1:
            break
        add_all(rows)
        if page_no == 1 and "events/page/2/" not in html:
            break
    if fetched_ok == 0:
        raise RuntimeError(f"Winkler Arts + Culture fetch blocked/failed ({last_err})")
    collected.sort(key=lambda e: (e["date"], e["time"]))
    return collected


def flyers_events() -> list[dict[str, Any]]:
    """Winkler Flyers home games. Away games outside the region are omitted."""
    raw = fetch(FLYERS_FEED).strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1]
    rows = json.loads(raw)[0]["sections"][0]["data"]
    today = site_today()
    season_start_year = today.year if today.month >= 8 else today.year - 1
    out: list[dict[str, Any]] = []
    for entry in rows:
        row = entry.get("row") or {}
        status = (row.get("game_status") or "").strip()
        if not status or status.startswith("Final"):
            continue
        home = row.get("home_team_city") or ""
        away = row.get("visiting_team_city") or ""
        if home != "Winkler":
            # Away games are played outside the Pembina Valley.
            continue
        match = re.match(r"([A-Za-z]{3})\.?\s+(\d{1,2})", row.get("date") or "")
        if not match:
            continue
        month = _MONTH_NUM.get(match.group(1).title())
        if not month:
            continue
        year = season_start_year if month >= 8 else season_start_year + 1
        try:
            day = _dt.date(year, month, int(match.group(2)))
        except ValueError:
            continue
        if not _keep_day(day):
            continue
        opponent = away
        venue = row.get("venue_name") or "Winkler Centennial Arena"
        clock = parse_clock(status) or status
        out.append(_event(
            id=f"flyers-{row.get('game_id')}",
            title=f"Winkler Flyers vs {opponent}",
            date=day.isoformat(),
            time=clock,
            link=f"{FLYERS_LINK}{row.get('game_id')}",
            source=FLYERS_SOURCE,
            description=venue,
            location=f"{venue}, Winkler",
            town="Winkler",
            category="sports",
        ))
    out.sort(key=lambda e: (e["date"], e["time"]))
    return out


# ---------------------------------------------------------------------------
# New sources
# ---------------------------------------------------------------------------

def _municipal_props(item: dict[str, Any]) -> dict[str, str]:
    props = {}
    for prop in (((item.get("XmlData") or {}).get("Data") or {}).get("Property") or []):
        name = prop.get("@name")
        if name:
            props[name] = prop.get("@value") or ""
    return props


def _municipal_month_events(
    url_template: str,
    source: str,
    town: str,
    id_prefix: str,
    link: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for year, month in _months_in_window():
        items = fetch_json(url_template.format(year=year, month=month))
        if not isinstance(items, list):
            continue
        for item in items:
            props = _municipal_props(item)
            title = clean_text(props.get("title") or "")
            start_raw = props.get("start") or item.get("BeginDate") or ""
            day = parse_iso_date(str(start_raw).replace("/", "-")[:10]) or parse_iso_date(
                str(item.get("BeginDate") or "")[:10]
            )
            if not title or not _keep_day(day):
                continue
            clock = parse_clock(str(start_raw))
            finish = parse_clock(str(props.get("finish") or ""))
            if clock and finish and finish != clock:
                clock = f"{clock} - {finish}"
            city = clean_text(props.get("city") or town)
            venue = clean_text(props.get("name") or props.get("address1") or "")
            location = ", ".join(b for b in (venue, city or town) if b)
            deid = item.get("DEId") or title
            out.append(_event(
                id=f"{id_prefix}-{deid}-{day.isoformat()}",
                title=title,
                date=day.isoformat(),
                time=clock,
                link=link,
                source=source,
                description=props.get("description") or props.get("summary") or "",
                location=location or town,
                town=city or town,
            ))
    out.sort(key=lambda e: (e["date"], e["time"]))
    return out


def altona_events() -> list[dict[str, Any]]:
    return _municipal_month_events(
        ALTONA_MONTH,
        "Town of Altona",
        "Altona",
        "altona",
        "https://altona.ca/upcoming-events",
    )


def carman_events() -> list[dict[str, Any]]:
    return _municipal_month_events(
        CARMAN_MONTH,
        "Town of Carman",
        "Carman",
        "carman",
        "https://carmandufferin.com/upcoming-events",
    )


def _civic_calendar(url_template: str, source: str, town: str, id_prefix: str, page: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for year, month in _months_in_window():
        data = fetch_json(
            url_template.format(month=month, year=year),
            headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"},
        )
        for item in data.get("monthly") or []:
            title = clean_text(item.get("name") or "")
            day = parse_iso_date(str(item.get("startdate") or ""))
            if not title or not _keep_day(day):
                continue
            lowered = title.lower()
            if "police board" in lowered or "board meeting" in lowered:
                continue
            clock = "" if item.get("AllDayEvent") else clean_text(item.get("starttime") or "")
            end_clock = clean_text(item.get("endtime") or "")
            if clock and end_clock:
                clock = f"{clock} - {end_clock}"
            out.append(_event(
                id=f"{id_prefix}-{item.get('id') or title}-{day.isoformat()}",
                title=title,
                date=day.isoformat(),
                time=clock,
                link=item.get("ExternalLink") or item.get("url") or page,
                source=source,
                description=item.get("EventsDescription") or "",
                location=town,
                town=town,
            ))
    return out


def winkler_city_events() -> list[dict[str, Any]]:
    return _civic_calendar(
        WINKLER_CITY_EVENTS,
        "City of Winkler",
        "Winkler",
        "winkler-city",
        "https://cityofwinkler.ca/p/upcoming-events",
    )


def rhineland_events() -> list[dict[str, Any]]:
    events = _civic_calendar(
        RHINELAND_EVENTS,
        "Municipality of Rhineland",
        "Altona",
        "rhineland",
        "https://www.rmofrhineland.com/p/community-events",
    )
    for ev in events:
        town = infer_town(ev.get("title"), ev.get("location")) or ""
        if "plum coulee" in (ev.get("title") or "").lower():
            town = "Plum Coulee"
        elif "gretna" in (ev.get("title") or "").lower():
            town = "Gretna"
        elif "rosenfeld" in (ev.get("title") or "").lower():
            town = "Rosenfeld"
        if town:
            ev["town"] = town
            ev["location"] = town
    return events


_EMMC_SKIP = re.compile(
    r"worship service|sunday school|bible study|offices closed|office closed|"
    r"committee|com mtg|council mtg|congregational meeting|wedding|rehearsal|"
    r"^youth$|^no youth$|adult ss",
    re.I,
)


def emmc_events() -> list[dict[str, Any]]:
    today = site_today()
    end = window_end()
    out: list[dict[str, Any]] = []
    page = 1
    while page <= 4:
        data = fetch_json(EMMC_API.format(start=today.isoformat(), end=end.isoformat(), page=page))
        rows = data.get("events") or []
        if not rows:
            break
        for item in rows:
            title = clean_text(item.get("title") or "")
            start_s = str(item.get("start_date") or "")
            day = parse_iso_date(start_s[:10])
            if not title or not _keep_day(day):
                continue
            if _EMMC_SKIP.search(title):
                continue
            venue = item.get("venue") or {}
            if isinstance(venue, list):
                venue = venue[0] if venue else {}
            location = "Winkler EMMC, Winkler"
            if isinstance(venue, dict) and venue.get("venue"):
                location = clean_text(
                    ", ".join(
                        b for b in (venue.get("venue"), venue.get("address"), venue.get("city") or "Winkler") if b
                    )
                )
            clock = parse_clock(start_s.split(" ", 1)[1]) if " " in start_s else ""
            out.append(_event(
                id=f"emmc-{item.get('id')}",
                title=title,
                date=day.isoformat(),
                time=clock,
                link=item.get("url") or "https://winkleremmc.com/events/",
                source="Winkler EMMC",
                description=item.get("description") or item.get("excerpt") or "",
                location=location,
                town="Winkler",
                category="community",
            ))
        if not data.get("next_rest_url"):
            break
        page += 1
    return out


_PUBLIC_ICE = re.compile(
    r"public skat|pre-?school skat|18\+\s*skat|senior skat|ice for tots|"
    r"home school skat|homeschool skat|shinny|stick\s*(?:&|and)\s*puck|"
    r"open hockey|drop[- ]in|parent\s*(?:&|and)\s*tot|community connections skate|"
    r"fun skate|pickleball",
    re.I,
)
_SKIP_ICE = re.compile(
    r"practice|maintenance|closed|rental|game slot|warmup|flood|private",
    re.I,
)


def _activenet_public(org: str, calendar_ids: list[int], source: str, town: str, page: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    base = f"https://anc.ca.apm.activecommunities.com/{org}/rest/onlinecalendar"
    for calendar_id in calendar_ids:
        try:
            filters = post_json(f"{base}/filters?locale=en-US", {"calendar_id": calendar_id})
        except Exception as exc:  # noqa: BLE001
            log(f"{source} calendar {calendar_id} filters failed: {exc!r}")
            continue
        body = filters.get("body") or {}
        centers = [c.get("id") for c in (body.get("center") or []) if c.get("id") is not None]
        facilities = [f.get("facility_id") for f in (body.get("facilities") or []) if f.get("facility_id") is not None]
        if not centers:
            continue
        payload: dict[str, Any] = {"calendar_id": calendar_id, "center_ids": centers}
        if facilities:
            payload["facility_ids"] = facilities
        try:
            data = post_json(f"{base}/multicenter/events?locale=en-US", payload)
        except Exception as exc:  # noqa: BLE001
            log(f"{source} calendar {calendar_id} events failed: {exc!r}")
            continue
        for center in (data.get("body") or {}).get("center_events") or []:
            for item in center.get("events") or []:
                title = clean_text(item.get("title") or "")
                start_s = str(item.get("start_time") or "")
                day = parse_iso_date(start_s[:10])
                if not title or not _keep_day(day):
                    continue
                if _SKIP_ICE.search(title) and not _PUBLIC_ICE.search(title):
                    continue
                if not _PUBLIC_ICE.search(title):
                    continue
                eid = f"{org}-{item.get('event_item_id')}-{start_s}"
                if eid in seen:
                    continue
                seen.add(eid)
                clock = parse_clock(start_s.split(" ", 1)[1] if " " in start_s else "")
                facility = ""
                facs = item.get("facilities") or []
                if facs:
                    facility = clean_text(facs[0].get("facility_name") or "")
                location = ", ".join(b for b in (facility, town) if b)
                out.append(_event(
                    id=eid,
                    title=title,
                    date=day.isoformat(),
                    time=clock,
                    link=page,
                    source=source,
                    location=location,
                    town=town,
                    category="sports",
                ))
    out.sort(key=lambda e: (e["date"], e["time"]))
    return out


def winkler_rec_events() -> list[dict[str, Any]]:
    # Indoor ice arenas and pickleball courts.
    return _activenet_public(
        "cityofwinkler",
        [2, 21],
        "Winkler Recreation",
        "Winkler",
        "https://anc.ca.apm.activecommunities.com/cityofwinkler/calendars?onlineSiteId=0&defaultCalendarId=2",
    )


def altona_rec_events() -> list[dict[str, Any]]:
    return _activenet_public(
        "townofaltonarecreation",
        [4],
        "Altona Recreation",
        "Altona",
        "https://anc.ca.apm.activecommunities.com/townofaltonarecreation/calendars",
    )


def carman_rec_events() -> list[dict[str, Any]]:
    return _activenet_public(
        "carmandufferinrecreation",
        [7, 8],
        "Carman Dufferin Recreation",
        "Carman",
        "https://anc.ca.apm.activecommunities.com/carmandufferinrecreation/calendars",
    )


def _morris_fetch(url: str, opener: Any) -> str:
    from event_common import UA
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-CA,en-US;q=0.9,en;q=0.8",
            "Referer": "https://events.townofmorris.ca/",
        },
    )
    with opener.open(req, timeout=45) as resp:
        return resp.read().decode("utf-8", "replace")


def morris_events() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    urls = ["https://events.townofmorris.ca/"]
    for year, month in _months_in_window():
        urls.append(f"https://events.townofmorris.ca/default/Month?StartDate={month:02d}/01/{year}")
    fetched_ok = 0
    last_err = ""
    for url in urls:
        try:
            html = fetch(url, headers={"Referer": "https://www.townofmorris.ca/"})
        except Exception as exc:  # noqa: BLE001
            last_err = repr(exc)
            log(f"Morris calendar {url} failed: {exc!r}")
            continue
        if is_bot_challenge(html):
            last_err = "bot challenge"
            log(f"Morris calendar {url} returned bot challenge")
            continue
        fetched_ok += 1
        for href, label in re.findall(
            r'href="(/default/Detail/[^"]+)"[^>]*aria-label="([^"]+)"',
            html,
            re.I,
        ):
            label = clean_text(label)
            m = re.search(
                r"View (.+?) on ([A-Za-z]{3} \d{1,2}, \d{4}) (\d{1,2}:\d{2} [ap]m)",
                label,
                re.I,
            )
            if not m:
                continue
            title = clean_text(m.group(1))
            if not _PUBLIC_ICE.search(title) and "public" not in title.lower():
                continue
            try:
                day = _dt.datetime.strptime(m.group(2), "%b %d, %Y").date()
            except ValueError:
                continue
            if not _keep_day(day):
                continue
            key = f"{day.isoformat()}|{title.lower()}|{m.group(3).lower()}"
            if key in seen:
                continue
            seen.add(key)
            clock = parse_clock(m.group(3))
            out.append(_event(
                id=f"morris-{href.rsplit('/', 1)[-1]}",
                title=title,
                date=day.isoformat(),
                time=clock,
                link=urljoin("https://events.townofmorris.ca/", href),
                source="Town of Morris",
                location="Morris Multiplex, Morris",
                town="Morris",
                category="sports",
            ))
    if fetched_ok == 0:
        raise RuntimeError(f"Town of Morris calendar fetch blocked/failed ({last_err})")
    return out


_GW_DAY_HEADER_RE = re.compile(r'<div class="day">\s*<h2>(.*?)</h2>', re.S)
_GW_A_TAG_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)
_GW_TITLE_RE = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S)
_GW_TIME_RE = re.compile(r"<p>\s*(\d{1,2}(?::\d{2})?\s*(?:AM|PM)?)\s*</p>", re.I)
_GW_LOCATION_RE = re.compile(r'<div[^>]*id="location"[^>]*>\s*<p>(.*?)</p>', re.S)


def _parse_listing_date(text: str) -> _dt.date | None:
    cleaned = re.sub(r"\s+", " ", clean_text(text))
    for fmt in ("%A, %B %d, %Y", "%A, %B %d %Y", "%a, %b %d, %Y"):
        try:
            return _dt.datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _iter_listing_wraps(body: str):
    for match in _GW_A_TAG_RE.finditer(body):
        attrs = match.group(1)
        if 'class="event-wrap"' not in attrs:
            continue
        href_m = re.search(r'href="([^"]+)"', attrs)
        if not href_m:
            continue
        href = href_m.group(1)
        if "/events/" not in href:
            continue
        yield href, match.group(2)


def gwevents_events() -> list[dict[str, Any]]:
    """Backup listing crawl. gwevents mirrors Pembina Valley Online with its own pagination."""
    today = site_today()
    end = window_end()
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    empty_streak = 0
    for page in range(1, 41):
        url = "https://pembinavalley.gwevents.ca/" if page == 1 else f"https://pembinavalley.gwevents.ca/?page={page}"
        try:
            html = fetch(url)
        except Exception as exc:  # noqa: BLE001
            log(f"gwevents page {page} failed: {exc!r}")
            empty_streak += 1
            if empty_streak >= 3:
                break
            continue
        parts = _GW_DAY_HEADER_RE.split(html)
        new_count = 0
        page_dates: list[_dt.date] = []
        for i in range(1, len(parts), 2):
            day = _parse_listing_date(parts[i])
            body = parts[i + 1] if i + 1 < len(parts) else ""
            if day is None:
                continue
            page_dates.append(day)
            if day < today or day > end:
                continue
            for href, inner in _iter_listing_wraps(body):
                link_match = re.search(r"/events/(\d+)", href)
                event_id = f"/events/{link_match.group(1)}" if link_match else href
                if event_id in seen:
                    continue
                seen.add(event_id)
                title_m = _GW_TITLE_RE.search(inner)
                title = clean_text(title_m.group(1) if title_m else "")
                time_m = _GW_TIME_RE.search(inner)
                time_str = time_m.group(1).strip() if time_m else ""
                loc_m = _GW_LOCATION_RE.search(inner)
                location = clean_text(loc_m.group(1) if loc_m else "")
                if not title:
                    continue
                out.append(_event(
                    id=event_id,
                    title=title,
                    date=day.isoformat(),
                    time=time_str,
                    link=f"https://www.pembinavalleyonline.com{event_id}",
                    source="pembinavalleyonline.com",
                    location=location,
                ))
                new_count += 1
        if new_count == 0:
            empty_streak += 1
            if empty_streak >= 4:
                break
        else:
            empty_streak = 0
        if page_dates and max(page_dates) > end and empty_streak >= 2:
            break
    return out


def _json_ld_events(html: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        stack = data if isinstance(data, list) else [data]
        for node in stack:
            if not isinstance(node, dict):
                continue
            items = []
            if node.get("@type") == "ItemList":
                items = [el.get("item") for el in (node.get("itemListElement") or []) if isinstance(el, dict)]
            elif node.get("@type") == "Event":
                items = [node]
            for item in items:
                if isinstance(item, dict) and item.get("@type") == "Event":
                    out.append(item)
    return out


def eventbrite_events() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for town in ("winkler", "morden", "altona", "carman", "steinbach"):
        # Steinbach browse pages still surface nearby Pembina Valley venues;
        # in_region() drops anything actually held outside the valley.
        url = f"https://www.eventbrite.ca/d/canada--manitoba--{town}/events/"
        try:
            html = fetch(url)
        except Exception as exc:  # noqa: BLE001
            log(f"Eventbrite {town} failed: {exc!r}")
            continue
        for item in _json_ld_events(html):
            name = clean_text(item.get("name") or "")
            day = parse_iso_date(str(item.get("startDate") or "")[:10])
            if not name or not _keep_day(day):
                continue
            loc = item.get("location") or {}
            if not isinstance(loc, dict):
                continue
            address = loc.get("address") or {}
            if not isinstance(address, dict):
                address = {}
            city = clean_text(address.get("addressLocality") or "")
            venue = clean_text(loc.get("name") or "")
            if not city and not venue:
                continue  # online / unlocated listing
            location = ", ".join(b for b in (venue, city) if b)
            link = item.get("url") or url
            key = f"{name.lower()}|{day.isoformat()}|{city.lower()}"
            if key in seen:
                continue
            seen.add(key)
            clock = ""
            start = str(item.get("startDate") or "")
            if "T" in start:
                clock = parse_clock(start.split("T", 1)[1])
            out.append(_event(
                id=f"eventbrite-{re.sub(r'[^a-z0-9]+', '-', name.lower())}-{day.isoformat()}",
                title=name,
                date=day.isoformat(),
                time=clock,
                link=link,
                source="Eventbrite",
                description=item.get("description") or "",
                location=location,
                town=city or infer_town(location),
            ))
    return out


def concert_hall_events() -> list[dict[str, Any]]:
    html = fetch("https://www.winklerconcerthall.ca/")
    titles: dict[str, str] = {}
    dates: dict[str, _dt.date] = {}
    clocks: dict[str, str] = {}
    for match in re.finditer(r'href="(/comingevents/[^"]+)"', html):
        href = match.group(1)
        window = html[match.start(): match.start() + 2500]
        title_m = re.search(r'data-title="([^"]+)"', window)
        if title_m and href not in titles:
            titles[href] = clean_text(title_m.group(1))
        date_m = re.search(
            r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s+(202\d)",
            window,
        )
        if date_m and href not in dates:
            try:
                dates[href] = _dt.datetime.strptime(
                    f"{date_m.group(1)} {date_m.group(2)} {date_m.group(3)}", "%B %d %Y"
                ).date()
            except ValueError:
                pass
        if href not in clocks:
            clock = parse_clock(window)
            if clock:
                clocks[href] = clock
    out: list[dict[str, Any]] = []
    for href, title in titles.items():
        day = dates.get(href)
        if not title or not _keep_day(day):
            continue
        out.append(_event(
            id=f"concert-hall-{day.isoformat()}-{re.sub(r'[^a-z0-9]+', '-', title.lower())[:40]}",
            title=title,
            date=day.isoformat(),
            time=clocks.get(href, ""),
            link=urljoin("https://www.winklerconcerthall.ca/", href),
            source="PW Enns Centennial Concert Hall",
            location="PW Enns Centennial Concert Hall, Winkler",
            town="Winkler",
            category="music",
        ))
    return out


def _squarespace_upcoming(url: str, source: str, town: str, location: str, category: str) -> list[dict[str, Any]]:
    data = fetch_json(url if "format=json" in url else url + ("&" if "?" in url else "?") + "format=json")
    items = data.get("upcoming") or data.get("items") or []
    out: list[dict[str, Any]] = []
    for item in items:
        title = clean_text(item.get("title") or "")
        start_ms = item.get("startDate")
        if not title or not start_ms:
            continue
        try:
            when = _dt.datetime.fromtimestamp(int(start_ms) / 1000, tz=_dt.timezone.utc)
            from event_common import manitoba_from_utc
            when = manitoba_from_utc(when)
        except (TypeError, ValueError, OSError):
            continue
        day = when.date()
        if not _keep_day(day):
            continue
        clock = format_clock(when.hour, when.minute) if (when.hour or when.minute) else ""
        link = urljoin(url.split("?")[0], item.get("fullUrl") or "")
        out.append(_event(
            id=f"{source.lower().replace(' ', '-')}-{item.get('id') or title}-{day.isoformat()}",
            title=title,
            date=day.isoformat(),
            time=clock,
            link=link,
            source=source,
            description=item.get("excerpt") or item.get("body") or "",
            location=location,
            town=town,
            category=category,
        ))
    return out


def gpac_events() -> list[dict[str, Any]]:
    events = _squarespace_upcoming(
        "https://www.goldenprairieartscouncil.com/events-1-1?format=json",
        "Golden Prairie Arts Council",
        "Carman",
        "Golden Prairie Arts Council, Carman",
        "arts",
    )
    return [ev for ev in events if "deadline" not in ev["title"].lower()]


def pembina_hills_events() -> list[dict[str, Any]]:
    listing = fetch_json("https://www.pembinahillsarts.com/events?format=json")
    items = listing.get("items") or listing.get("upcoming") or []
    out: list[dict[str, Any]] = []
    for item in items:
        title = clean_text(item.get("title") or "")
        path = item.get("fullUrl") or ""
        if not title or not path:
            continue
        start_ms = item.get("startDate")
        day = None
        clock = ""
        if start_ms:
            try:
                when = _dt.datetime.fromtimestamp(int(start_ms) / 1000, tz=_dt.timezone.utc)
                day = when.date()
                clock = format_clock(when.hour, when.minute) if (when.hour or when.minute) else ""
            except (TypeError, ValueError, OSError):
                day = None
        if day is None:
            try:
                detail = fetch(urljoin("https://www.pembinahillsarts.com/", path))
            except Exception:
                continue
            m = re.search(
                r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
                r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
                r"\s+(\d{1,2})(?:\s*[|–-]\s*(\d{1,2}:\d{2}\s*[AP]M))?",
                detail,
                re.I,
            )
            if not m:
                continue
            month_token = m.group(1)[:3].title()
            month = _MONTH_NUM.get(month_token)
            year = site_today().year
            if month and month < site_today().month - 1:
                year += 1
            try:
                day = _dt.date(year, month or 1, int(m.group(2)))
            except ValueError:
                continue
            if m.group(3):
                clock = parse_clock(m.group(3))
        if not _keep_day(day):
            continue
        out.append(_event(
            id=f"pembina-hills-{item.get('id') or title}-{day.isoformat()}",
            title=title,
            date=day.isoformat(),
            time=clock,
            link=urljoin("https://www.pembinahillsarts.com/", path),
            source="Pembina Hills Arts Council",
            location="Pembina Hills Arts Council, Morden",
            town="Morden",
            category="arts",
        ))
    return out


SOURCES: list[tuple[str, Callable[[], list[dict[str, Any]]]]] = [
    ("South Central Regional Library", scrl_events),
    ("Winkler Arts + Culture", winkler_arts_events),
    ("Winkler Flyers", flyers_events),
    ("pembinavalley.gwevents.ca", gwevents_events),
    ("Town of Altona", altona_events),
    ("Town of Carman", carman_events),
    ("City of Winkler", winkler_city_events),
    ("Municipality of Rhineland", rhineland_events),
    ("Winkler EMMC", emmc_events),
    ("Winkler Recreation", winkler_rec_events),
    ("Altona Recreation", altona_rec_events),
    ("Carman Dufferin Recreation", carman_rec_events),
    ("Town of Morris", morris_events),
    ("Eventbrite", eventbrite_events),
    ("PW Enns Centennial Concert Hall", concert_hall_events),
    ("Golden Prairie Arts Council", gpac_events),
    ("Pembina Hills Arts Council", pembina_hills_events),
]


def extra_events() -> list[dict[str, Any]]:
    """Every event from the extra sources, best-effort."""
    events: list[dict[str, Any]] = []
    SOURCE_COUNTS.clear()
    SOURCE_STATUS.clear()
    for name, loader in SOURCES:
        try:
            rows = loader() or []
        except Exception as exc:  # noqa: BLE001 - upstream feeds come and go
            log(f"{name} failed: {exc!r}")
            SOURCE_COUNTS[name] = 0
            SOURCE_STATUS[name] = f"failed: {type(exc).__name__}: {str(exc)[:120]}"
            continue
        SOURCE_COUNTS[name] = len(rows)
        SOURCE_STATUS[name] = "ok"
        jan = sum(1 for ev in rows if str(ev.get("date") or "").startswith("2027-01") or str(ev.get("date") or "")[5:7] == "01")
        log(f"{name}: {len(rows)} event(s), {jan} in January")
        events.extend(rows)
    return events


def merge(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append extra-source events, then let the caller run cross-source dedupe."""
    before = len(events)
    events.extend(extra_events())
    log(f"combined extra sources: {len(events) - before} row(s) before dedupe")
    events.sort(key=lambda e: (e.get("date", ""), e.get("time", "")))
    return events


if __name__ == "__main__":
    for ev in extra_events():
        print(ev["date"], "|", ev.get("source"), "|", ev["title"], "|", ev["time"])
    print("counts", SOURCE_COUNTS)
