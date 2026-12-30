"""Curated local events that the crawlers do not carry.

The fetchers only see pembinavalleyonline.com and gwevents.ca. Programs run by
the City of Morden recreation department are not listed on either, so they are
maintained by hand in `manual_events.json` and merged into every fetch.

Two shapes are supported:

  fixed date   {"date": "2026-11-24", ...}
  recurring    {"weekdays": [2], ...}   -> every matching date in the fetch
               window, so an ongoing weekly program stays on the calendar
               instead of showing only the next occurrence.

Dedup rule matches the rest of the pipeline: same title + same date = one record.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any, Iterable

REPO_DIR = Path(__file__).resolve().parent
MANUAL_EVENTS_JSON = REPO_DIR / "manual_events.json"
WINDOW_DAYS = 60

# Monday=0 .. Sunday=6, matching datetime.date.weekday()
WEEKDAYS = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "weds": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}


def _today() -> datetime.date:
    """Manitoba-local today, matching fetch_events.site_today()."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("America/Winnipeg")).date()
    except Exception:
        return datetime.date.today()


def _weekday_nums(days: Iterable[Any]) -> list[int]:
    nums: list[int] = []
    for d in days:
        if isinstance(d, int) and 0 <= d <= 6:
            nums.append(d)
        elif isinstance(d, str) and d.strip().lower() in WEEKDAYS:
            nums.append(WEEKDAYS[d.strip().lower()])
    return nums


def occurrences_in_window(
    weekdays: Iterable[Any],
    today: datetime.date | None = None,
    days: int = WINDOW_DAYS,
) -> list[datetime.date]:
    """Every date in [today, today+days] whose weekday is in `weekdays`."""
    today = today or _today()
    wanted = set(_weekday_nums(weekdays))
    if not wanted:
        return []
    out: list[datetime.date] = []
    for offset in range(days + 1):
        candidate = today + datetime.timedelta(days=offset)
        if candidate.weekday() in wanted:
            out.append(candidate)
    return out


def next_occurrence(weekdays: Iterable[int],
                    today: datetime.date | None = None) -> datetime.date:
    """Earliest date >= today whose weekday is in `weekdays`."""
    found = occurrences_in_window(weekdays, today=today, days=7)
    return found[0] if found else (today or _today())


def load_manual(today: datetime.date | None = None) -> list[dict[str, Any]]:
    """Read the curated list, expanding recurring entries across the window."""
    if not MANUAL_EVENTS_JSON.exists():
        return []
    try:
        raw = json.loads(MANUAL_EVENTS_JSON.read_text(encoding="utf-8"))
    except Exception:
        return []
    today = today or _today()
    window_end = today + datetime.timedelta(days=WINDOW_DAYS)
    out: list[dict[str, Any]] = []
    for entry in raw.get("events", []):
        base = dict(entry)
        base.setdefault("source", "local_curation")
        if base.get("location") and not base.get("town"):
            base["town"] = base["location"]
        if base.get("date"):
            try:
                day = datetime.date.fromisoformat(str(base["date"]))
            except ValueError:
                continue
            if today <= day <= window_end:
                out.append(base)
            continue
        days = base.pop("weekdays", None)
        if not days:
            continue
        stem = str(base.get("id") or base.get("title") or "manual")
        for day in occurrences_in_window(days, today=today):
            ev = dict(base)
            ev["date"] = day.isoformat()
            ev["id"] = f"{stem}-{day.isoformat()}"
            out.append(ev)
    return out


def merge(events: list[dict[str, Any]],
          today: datetime.date | None = None) -> list[dict[str, Any]]:
    """Append curated events the crawl did not already carry, then re-sort.

    Mutates and returns `events`. A recurring entry whose computed date already
    exists is skipped, so running twice on the same day is a no-op.
    """
    have = {(e.get("title", "").strip().lower(), e.get("date")) for e in events}
    added = 0
    for ev in load_manual(today):
        key = (ev.get("title", "").strip().lower(), ev.get("date"))
        if key in have:
            continue
        events.append(ev)
        have.add(key)
        added += 1
    if added:
        events.sort(key=lambda e: (e.get("date", ""), e.get("time", "")))
    return events
