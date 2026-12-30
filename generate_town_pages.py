#!/usr/bin/env python3
"""Build crawlable town and weekend pages from events.json.

The daily publish writes events.json (fetch_events.py, and the external
publish guard). This script turns that file into real HTML so search
engines can see upcoming events without running the site's JavaScript.

Run it directly:

    python3 generate_town_pages.py

fetch_events.py calls generate() after it writes events.json. A GitHub
Actions workflow also runs this on every events.json push to main, and
each morning, so a publish that does not go through fetch_events.py still
refreshes the pages.

Each event also gets /events/<slug>/index.html. The slug is the name,
date, and town. event-slugs.json keeps an id on the same slug after the
title is edited. Upcoming pages are in the sitemap. A page whose date
has passed stays at the same URL with eventStatus EventScheduled, is
marked noindex, and is left out of the sitemap. Pages for events that
later disappear from events.json are not deleted.

Weekend email signup
--------------------
There is no backend. SIGNUP_CONFIGURED stays False until Viktor points
SIGNUP_ACTION at a free provider. While it is false, every generated page
says signups are coming soon and the form opens an email to CONTACT_EMAIL
instead of posting the address anywhere.

Buttondown (free) is the closest match for this form. After creating a
username there, set:

    SIGNUP_CONFIGURED = True
    SIGNUP_ACTION = "https://buttondown.com/api/emails/embed-subscribe/USERNAME"

Then run this script again (or wait for the next events.json publish).
The form already posts method="post" with name="email" and a hidden
embed=1 field, which is what that endpoint expects. Do not turn
SIGNUP_CONFIGURED on while SIGNUP_ACTION is still the example.com
placeholder.
"""

from __future__ import annotations

import datetime
import html
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote

REPO_DIR = Path(__file__).resolve().parent
EVENTS_JSON = REPO_DIR / "events.json"
SITEMAP_PATH = REPO_DIR / "sitemap.xml"
EVENTS_DIR = REPO_DIR / "events"
SLUGS_PATH = REPO_DIR / "event-slugs.json"
SITE = "https://pembinaevents.ca"
OG_IMAGE = f"{SITE}/og-image.jpg"
WINNIPEG = "America/Winnipeg"

# Viktor: leave this false until SIGNUP_ACTION is a real endpoint you own.
# The example.com URL is a marker, not a destination.
SIGNUP_CONFIGURED = False
SIGNUP_ACTION = "https://example.com/pembina-weekend-signup"
CONTACT_EMAIL = "boomsecure@protonmail.com"
# Listing sites and internal tags are not the event organizer.
SKIP_ORGANIZERS = {"pembinavalleyonline.com", "local_curation"}

TOWN_PATTERNS: dict[str, re.Pattern[str]] = {
    "Winkler": re.compile(r"\bWinkler\b", re.I),
    "Morden": re.compile(r"\bMorden\b", re.I),
    "Altona": re.compile(r"\bAltona\b", re.I),
    "Carman": re.compile(r"\bCarman\b", re.I),
    "Plum Coulee": re.compile(r"\bPlum\s+Coulee\b", re.I),
}

# slug, kind, town, title, h1, description, intro
# kind "town" filters by venue. kind "weekend" is the coming Friday–Sunday.
PAGES: list[dict[str, str]] = [
    {
        "slug": "winkler",
        "kind": "town",
        "town": "Winkler",
        "title": "Winkler Events · Pembina Valley, Manitoba",
        "h1": "Events in Winkler",
        "description": (
            "Upcoming events in Winkler, Manitoba, from arenas, the library, "
            "and town halls. See what's on this weekend and beyond in the Pembina Valley."
        ),
        "intro": (
            "Winkler is the largest town in the Pembina Valley. This page lists "
            "upcoming events whose venue is in Winkler — skating, library programs, "
            "concerts, and community gatherings — and it is rebuilt every day."
        ),
    },
    {
        "slug": "morden",
        "kind": "town",
        "town": "Morden",
        "title": "Morden Events · Pembina Valley, Manitoba",
        "h1": "Events in Morden",
        "description": (
            "Upcoming events in Morden, Manitoba, including the Access Event Centre "
            "and local halls. See what's on this weekend and beyond in the Pembina Valley."
        ),
        "intro": (
            "Morden's calendar covers the Access Event Centre, school gyms, and "
            "local halls. These are the upcoming events that name Morden in the "
            "venue, refreshed every day from the Pembina Valley list."
        ),
    },
    {
        "slug": "altona",
        "kind": "town",
        "town": "Altona",
        "title": "Altona Events · Pembina Valley, Manitoba",
        "h1": "Events in Altona",
        "description": (
            "Upcoming events in Altona, Manitoba: concerts, community programs, "
            "and family activities. See what's on this weekend and beyond in the Pembina Valley."
        ),
        "intro": (
            "Altona's page gathers upcoming concerts, community programs, and "
            "other events held in town. It is generated every day from the same "
            "calendar as the rest of Pembina Valley Events."
        ),
    },
    {
        "slug": "carman",
        "kind": "town",
        "town": "Carman",
        "title": "Carman Events · Pembina Valley, Manitoba",
        "h1": "Events in Carman",
        "description": (
            "Upcoming events in Carman, Manitoba, including community programs "
            "and local venues. See what's on this weekend and beyond in the Pembina Valley."
        ),
        "intro": (
            "Carman events show up here when the venue is in Carman, including "
            "community programs on Main Street. The page is rebuilt every day "
            "and only lists events that are still ahead."
        ),
    },
    {
        "slug": "plum-coulee",
        "kind": "town",
        "town": "Plum Coulee",
        "title": "Plum Coulee Events · Pembina Valley, Manitoba",
        "h1": "Events in Plum Coulee",
        "description": (
            "Upcoming events in Plum Coulee, Manitoba. Community gatherings and "
            "local programs, refreshed daily, including what's on this weekend in the Pembina Valley."
        ),
        "intro": (
            "Plum Coulee is smaller, so this list is short on purpose. When a "
            "venue in Plum Coulee is on the Pembina Valley calendar, the upcoming "
            "date appears here the same day."
        ),
    },
    {
        "slug": "this-weekend",
        "kind": "weekend",
        "town": "",
        "title": "This Weekend in the Pembina Valley, Manitoba",
        "h1": "This Weekend in the Pembina Valley",
        "description": (
            "See what's on this weekend in Winkler, Morden, Altona, Carman, and Plum Coulee. "
            "Friday through Sunday events across the Pembina Valley, Manitoba."
        ),
        "intro": (
            "Friday through Sunday in the Pembina Valley, using Manitoba time. "
            "The list covers Winkler, Morden, Altona, Carman, Plum Coulee, and "
            "nearby communities, and it drops a day once that day has passed."
        ),
    },
]

PAGE_CSS = """
  :root {
    --bg: #0b1220;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #f59e0b;
    --gold: #f59e0b;
    --gold-2: #fbbf24;
    --navy: #0f172a;
    --line: rgba(255,255,255,0.1);
    --radius: 20px;
    --font: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    font-family: var(--font);
    background: var(--bg);
    color: var(--text);
    line-height: 1.6;
    min-height: 100vh;
    -webkit-font-smoothing: antialiased;
  }
  a { color: var(--gold-2); }
  .logo-header {
    display: flex;
    flex-direction: column;
    align-items: center;
    max-width: 1160px;
    margin: 0 auto;
    padding: 12px 18px 4px;
  }
  .logo-header a { display: block; width: 100%; }
  .logo-img { width: 100%; max-width: 100%; height: auto; display: block; }
  .wrap { max-width: 1160px; margin: 0 auto; padding: 22px 18px 8px; }
  .back-row { margin: 0 0 14px; display: flex; flex-wrap: wrap; gap: 8px; }
  .back-main {
    display: inline-flex;
    align-items: center;
    min-height: 44px;
    padding: 10px 14px;
    border-radius: 14px;
    font-weight: 800;
    font-size: 0.9rem;
    background: rgba(15, 23, 42, 0.55);
    border: 1px solid rgba(255,255,255,0.12);
    color: #e2e8f0;
    text-decoration: none;
  }
  .back-main:hover {
    background: rgba(255,255,255,0.08);
    color: #fff;
    border-color: rgba(255,255,255,0.25);
  }
  .town-nav { display: flex; flex-wrap: wrap; gap: 0; margin: 0 0 16px; }
  .town-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 4px 10px;
    margin: 0 4px 4px 0;
    border-radius: 999px;
    border: 1px solid rgba(255,255,255,0.15);
    background: rgba(255,255,255,0.05);
    color: #e2e8f0;
    font-family: inherit;
    font-size: 0.75rem;
    font-weight: 600;
    line-height: 1.2;
    text-decoration: none;
    cursor: pointer;
    transition: all 0.2s ease;
  }
  .town-btn:hover { background: rgba(245, 158, 11, 0.15); border-color: #f59e0b; color: #f59e0b; }
  .town-btn.active { background: #f59e0b; color: #0b1220; border-color: #f59e0b; font-weight: 700; }
  .card {
    background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    border: 1px solid rgba(255,255,255,0.1);
    border-radius: var(--radius);
    padding: 18px;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.35);
    margin-bottom: 18px;
  }
  h1 {
    font-size: 1.35rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    margin: 0 0 10px;
    color: #f59e0b;
  }
  .intro, .window { color: #e2e8f0; font-size: 0.95rem; margin: 0 0 8px; }
  .window { color: var(--muted); }
  .share { display: flex; flex-wrap: wrap; margin: 12px 0 16px; }
  .share .town-btn { min-height: 36px; padding: 8px 12px; font-size: 0.82rem; }
  [hidden] { display: none !important; }
  .day-section { margin-bottom: 14px; }
  .day-header time { flex: 1; text-align: center; }
  .day-pad { visibility: hidden; }
  .day-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    width: 100%;
    padding: 14px 16px;
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.1);
    border-radius: var(--radius);
    margin: 0 0 6px;
    font-size: 0.95rem;
    font-weight: 700;
    color: var(--text);
  }
  .event-count {
    background: var(--accent);
    color: #0f172a;
    font-size: 0.72rem;
    font-weight: 800;
    padding: 2px 8px;
    border-radius: 999px;
    margin-left: 10px;
    flex-shrink: 0;
  }
  .event-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
  .day-event {
    border-radius: 999px;
    padding: 11px 18px;
    border: 1px solid rgba(255,255,255,0.12);
    background: rgba(15, 23, 42, 0.85);
    box-shadow: 0 2px 6px rgba(15,23,42,0.25);
    color: #e2e8f0;
    text-align: center;
  }
  .day-event .title { font-weight: 900; font-size: 1rem; display: block; margin: 0 auto 4px; color: inherit; text-decoration: none; }
  .day-event .title:hover { text-decoration: underline; }
  .day-event .time { color: inherit; opacity: 0.85; font-size: 0.82rem; display: block; }
  .day-event .desc, .day-event .source { display: block; color: var(--muted); font-size: 0.82rem; font-weight: 500; margin-top: 6px; }
  .day-event[data-category="community"] { border-left: 4px solid #3b82f6; color: #3b82f6; }
  .day-event[data-category="family"] { border-left: 4px solid #a855f7; color: #a855f7; }
  .day-event[data-category="sports"] { border-left: 4px solid #10b981; color: #10b981; }
  .day-event[data-category="outdoors"] { border-left: 4px solid #14b8a6; color: #14b8a6; }
  .day-event[data-category="faith"] { border-left: 4px solid #a855f7; color: #a855f7; }
  .empty { color: var(--muted); margin: 8px 0; }
  .facts { margin: 0 0 14px; }
  .facts div { display: flex; gap: 12px; flex-wrap: wrap; margin: 0 0 6px; }
  .facts dt { margin: 0; min-width: 5.5rem; font-weight: 800; color: #f59e0b; }
  .facts dd { margin: 0; color: #e2e8f0; }
  .event-body { margin: 0 0 14px; color: #e2e8f0; }
  a.ticket { margin-top: 4px; }
  .signup h2 { margin: 0 0 8px; font-size: 1.15rem; font-weight: 800; color: #f59e0b; }
  .signup p { margin: 0 0 12px; color: #e2e8f0; }
  .signup form { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .signup label { font-weight: 700; }
  .signup input[type="email"] {
    font: inherit;
    font-size: 16px;
    color: var(--text);
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.15);
    border-radius: 999px;
    min-height: 44px;
    padding: 10px 14px;
    width: min(100%, 280px);
  }
  .signup button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 44px;
    padding: 8px 14px;
    border-radius: 999px;
    border: 1px solid #f59e0b;
    background: #f59e0b;
    color: #0b1220;
    font: inherit;
    font-weight: 800;
    font-size: 0.9rem;
    cursor: pointer;
  }
  .signup button:hover { background: #fbbf24; }
  .signup-status { margin: 10px 0 0; color: var(--muted); font-size: 0.92rem; }
  .updated { color: var(--muted); font-size: 0.9rem; margin: 0 0 8px; }
  .site-footer {
    text-align: center;
    padding: 28px 18px;
    color: #ffffff;
    font-size: 0.92rem;
    margin-top: 18px;
    background: #0f172a;
    border-top: 1px solid rgba(255,255,255,0.08);
  }
  .site-footer a { color: #fbbf24; font-weight: 700; text-decoration: none; }
  .site-footer a:hover { text-decoration: underline; }
"""


def winnipeg_today() -> datetime.date:
    """Today's date in Manitoba. The publish hosts run on UTC."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.datetime.now(ZoneInfo(WINNIPEG)).date()
    except Exception:
        utc = datetime.datetime.now(datetime.timezone.utc)
        year = utc.year
        march = datetime.datetime(year, 3, 8, tzinfo=datetime.timezone.utc)
        march += datetime.timedelta(days=(6 - march.weekday()) % 7)
        november = datetime.datetime(year, 11, 1, tzinfo=datetime.timezone.utc)
        november += datetime.timedelta(days=(6 - november.weekday()) % 7)
        # Manitoba stays on UTC−5 year-round from 8 March 2026.
        if utc.date() >= datetime.date(2026, 3, 8):
            offset = -5
        else:
            offset = -5 if march <= utc < november else -6
        return (utc + datetime.timedelta(hours=offset)).date()


def coming_weekend(today: datetime.date) -> tuple[datetime.date, datetime.date]:
    """Friday through Sunday for the weekend underway, or the next one.

    Monday through Friday uses this week's Friday. Saturday and Sunday
    use the Friday that already opened this weekend. Callers still drop
    dates before today, so a Saturday run lists Saturday and Sunday.
    """
    weekday = today.weekday()  # Monday = 0
    if weekday <= 4:
        friday = today + datetime.timedelta(days=4 - weekday)
    else:
        friday = today - datetime.timedelta(days=weekday - 4)
    return friday, friday + datetime.timedelta(days=2)


def venue_text(event: dict) -> str:
    """Towns are matched on the location field or the venue line.

    The venue is usually the text after the time, in `time`
    ("10:00 AM · Morden Alliance Church, Morden, Manitoba"). The whole
    time string is included because a town name does not appear in a
    clock time, and a few entries are only a place. Titles are ignored
    so an away game does not get filed in the town it is leaving.
    """
    parts: list[str] = []
    location = event.get("location")
    if location:
        parts.append(str(location))
    when = event.get("time")
    if when:
        parts.append(str(when))
    return " ".join(parts)


def matches_town(event: dict, town: str) -> bool:
    pattern = TOWN_PATTERNS.get(town)
    if pattern is None:
        return False
    return pattern.search(venue_text(event)) is not None


def parse_date(value: object) -> datetime.date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return datetime.date.fromisoformat(value[:10])
    except ValueError:
        return None


def time_sort_key(time_str: object) -> int:
    text = str(time_str or "").strip()
    match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?", text, re.I)
    if not match:
        return 9999
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = (match.group(3) or "").upper()
    if meridiem == "PM" and hour < 12:
        hour += 12
    if meridiem == "AM" and hour == 12:
        hour = 0
    return hour * 100 + minute


def clean_text(value: object) -> str:
    """Turn stored HTML entities into plain text.

    Some feeds store titles already escaped, sometimes more than once
    (`Sawatzky&amp;amp;#39;s`). Unescape until the text stops changing,
    then the page escapes it exactly once.
    """
    raw = str(value or "")
    for _ in range(4):
        nxt = html.unescape(raw)
        if nxt == raw:
            break
        raw = nxt
    raw = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def clip(value: object, limit: int = 220) -> str:
    text = clean_text(value)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "…"


def safe_url(value: object) -> str | None:
    url = str(value or "").strip()
    if url.startswith("https://") or url.startswith("http://"):
        return url
    return None


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def format_long(day: datetime.date) -> str:
    return f"{day.strftime('%A, %B')} {day.day}, {day.year}"


def format_short(day: datetime.date) -> str:
    """Same date line the home week list uses: Wednesday, Dec 16."""
    return f"{day.strftime('%A')}, {day.strftime('%b')} {day.day}"


def load_events() -> tuple[list[dict], str]:
    data = json.loads(EVENTS_JSON.read_text(encoding="utf-8"))
    events = data.get("events")
    if not isinstance(events, list):
        raise ValueError("events.json is missing an events list")
    updated = str(data.get("last_updated") or "")[:10]
    return events, updated


def select_events(spec: dict[str, str], events: list[dict], today: datetime.date) -> tuple[list[dict], datetime.date | None, datetime.date | None]:
    friday: datetime.date | None = None
    sunday: datetime.date | None = None
    chosen: list[dict] = []
    if spec["kind"] == "weekend":
        friday, sunday = coming_weekend(today)
    for event in events:
        day = parse_date(event.get("date"))
        if day is None or day < today:
            continue
        if spec["kind"] == "town" and not matches_town(event, spec["town"]):
            continue
        if friday is not None and sunday is not None and not (friday <= day <= sunday):
            continue
        chosen.append(event)
    chosen.sort(key=lambda event: (str(event.get("date") or ""), time_sort_key(event.get("time")), clean_text(event.get("title"))))
    return chosen, friday, sunday


def render_event(event: dict) -> str:
    title = clean_text(event.get("title")) or "Untitled event"
    when = clean_text(event.get("time"))
    description = clip(event.get("description") or "")
    source = clean_text(event.get("source") or "")
    url = safe_url(event.get("link"))
    category = clean_text(event.get("category") or "").lower()
    category_attr = f' data-category="{esc(category)}"' if category else ""
    page_slug = str(event.get("_slug") or "")
    if page_slug:
        title_html = f'<a class="title" href="/events/{esc(page_slug)}/">{esc(title)}</a>'
    elif url:
        title_html = f'<a class="title" href="{esc(url)}">{esc(title)}</a>'
    else:
        title_html = f'<span class="title">{esc(title)}</span>'
    time_html = f'<span class="time">{esc(when)}</span>' if when else ""
    desc_html = f'<span class="desc">{esc(description)}</span>' if description else ""
    if url:
        source_html = f'<a class="source" href="{esc(url)}">{esc(source or "Tickets and details")}</a>'
    elif source:
        source_html = f'<span class="source">{esc(source)}</span>'
    else:
        source_html = ""
    return (
        f'          <li class="day-event"{category_attr}>\n'
        f"            {title_html}\n"
        f"            {time_html}\n"
        f"            {desc_html}\n"
        f"            {source_html}\n"
        "          </li>"
    )


def render_days(events: list[dict]) -> str:
    if not events:
        return ""
    blocks: list[str] = []
    current: datetime.date | None = None
    bucket: list[str] = []

    def flush() -> None:
        if current is None:
            return
        inner = "\n".join(bucket)
        blocks.append(
            "      <section class=\"day-section\">\n"
            "        <h2 class=\"day-header\">"
            f'<span class="event-count day-pad" aria-hidden="true">{len(bucket)}</span>'
            f'<time datetime="{current.isoformat()}">{esc(format_short(current))}</time>'
            f'<span class="event-count">{len(bucket)}</span></h2>\n'
            "        <ul class=\"event-list\">\n"
            f"{inner}\n"
            "        </ul>\n"
            "      </section>"
        )

    for event in events:
        day = parse_date(event.get("date"))
        if day is None:
            continue
        if current is not None and day != current:
            flush()
            bucket = []
        current = day
        bucket.append(render_event(event))
    flush()
    return "\n".join(blocks)


def place_links(current_slug: str) -> str:
    """Town bubbles in the home-page filter style. The open page is active."""
    ordered = [page for page in PAGES if page["kind"] == "weekend"] + [
        page for page in PAGES if page["kind"] == "town"
    ]
    links: list[str] = []
    for page in ordered:
        label = "This weekend" if page["kind"] == "weekend" else page["town"]
        active = page["slug"] == current_slug
        current = ' class="town-btn active" aria-current="page"' if active else ' class="town-btn"'
        links.append(f'<a href="/{page["slug"]}/"{current}>{esc(label)}</a>')
    return "\n        ".join(links)


def back_link() -> str:
    return '<p class="back-row"><a class="back-main" href="/#page-activities">← Back to Pembina Valley Events</a></p>'


def signup_block() -> str:
    """Email form. Unconfigured forms mailto the owner and say so in the HTML."""
    note_id = "signup-status"
    if SIGNUP_CONFIGURED:
        if "example.com" in SIGNUP_ACTION:
            raise ValueError("SIGNUP_CONFIGURED is true but SIGNUP_ACTION is still the example.com placeholder")
        return f"""    <section class="card signup" id="weekend-email" aria-labelledby="signup-heading">
      <h2 id="signup-heading">This weekend by email</h2>
      <p>One email a week covering Friday through Sunday in the Pembina Valley. Unsubscribe from any message.</p>
      <form id="weekend-signup" method="post" action="{esc(SIGNUP_ACTION)}" data-signup-configured="true">
        <label for="signup-email">Email</label>
        <input id="signup-email" name="email" type="email" autocomplete="email" required placeholder="you@example.com">
        <input type="hidden" name="embed" value="1">
        <button type="submit">Get the weekend list</button>
      </form>
    </section>"""
    mailto = (
        "mailto:"
        + CONTACT_EMAIL
        + "?subject="
        + quote("Add me to the Pembina Valley weekend list")
    )
    return f"""    <section class="card signup" id="weekend-email" aria-labelledby="signup-heading">
      <h2 id="signup-heading">This weekend by email</h2>
      <p>A weekly note of what's on Friday through Sunday in the Pembina Valley.</p>
      <!-- SIGNUP PLACEHOLDER: {SIGNUP_ACTION}
           Signups are not connected yet. This form emails {CONTACT_EMAIL}.
           To turn it on, set SIGNUP_CONFIGURED and SIGNUP_ACTION in generate_town_pages.py
           (Buttondown: https://buttondown.com/api/emails/embed-subscribe/USERNAME)
           and regenerate this page. Do not post addresses to the placeholder. -->
      <form id="weekend-signup" method="post" enctype="text/plain" action="{esc(mailto)}" data-signup-configured="false" data-signup-endpoint="{esc(SIGNUP_ACTION)}">
        <label for="signup-email">Email</label>
        <input id="signup-email" name="email" type="email" autocomplete="email" required placeholder="you@example.com">
        <button type="submit">Email me the list</button>
      </form>
      <p class="signup-status" id="{note_id}" role="status">Signups are coming soon. Sending your address opens an email to the site owner so you can ask to be added. Nothing is stored by this page.</p>
    </section>"""


def share_block(page_url: str, title: str) -> str:
    """Generic share controls for the town and weekend pages."""
    facebook = "https://www.facebook.com/sharer/sharer.php?u=" + quote(page_url, safe="")
    tweet = "https://twitter.com/intent/tweet?url=" + quote(page_url, safe="") + "&text=" + quote(title, safe="")
    return f"""    <div class="share" role="group" aria-label="Share this page">
      <a class="town-btn" href="{esc(facebook)}" target="_blank" rel="noopener noreferrer">Facebook</a>
      <a class="town-btn" href="{esc(tweet)}" target="_blank" rel="noopener noreferrer">X</a>
      <button type="button" class="town-btn" data-share="copy" data-url="{esc(page_url)}">Copy link</button>
      <button type="button" class="town-btn" data-share="native" data-url="{esc(page_url)}" data-text="{esc(title)}" hidden>Share</button>
    </div>"""


_SOCIAL_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.|mobile\.|l\.)?"
    r"(?:facebook\.com|fb\.me|fb\.com|x\.com|twitter\.com)"
    r"(?:/[^\s<>\"']*)?",
    re.I,
)


def _clean_social_url(raw: str) -> str:
    url = raw.strip().rstrip(").,;]>\"'")
    if not url.lower().startswith("http"):
        url = "https://" + url
    return url


def _social_kind(url: str) -> str:
    """'facebook', 'x', or '' when the URL is not that event's own page."""
    lowered = url.lower()
    host = lowered.split("/", 3)[2] if lowered.startswith("http") else ""
    if host.startswith("www."):
        host = host[4:]
    path = "/" + lowered.split("/", 3)[-1] if lowered.count("/") >= 3 else "/"
    if host in {"facebook.com", "m.facebook.com", "l.facebook.com", "fb.me", "fb.com"}:
        if path in {"", "/"} or path.startswith(("/sharer", "/share", "/dialog")):
            return ""
        return "facebook"
    if host in {"x.com", "twitter.com", "mobile.twitter.com"}:
        if path in {"", "/"} or path.startswith(("/intent", "/share")):
            return ""
        return "x"
    return ""


def event_social_urls(event: dict) -> tuple[str, str]:
    """Facebook and X URLs that belong to this event. Empty strings when absent."""
    facebook = ""
    xtwitter = ""
    found_fb: list[str] = []
    found_x: list[str] = []
    for value in event.values():
        if not isinstance(value, str):
            continue
        for match in _SOCIAL_URL_RE.findall(value):
            url = _clean_social_url(match)
            kind = _social_kind(url)
            if kind == "facebook":
                found_fb.append(url)
            elif kind == "x":
                found_x.append(url)
    for url in found_fb:
        if "/events/" in url.lower():
            facebook = url
            break
    if not facebook and found_fb:
        facebook = found_fb[0]
    if found_x:
        xtwitter = found_x[0]
    return facebook, xtwitter


def event_social_block(event: dict) -> str:
    """Buttons for the event's own Facebook or X page. Nothing when it has neither."""
    facebook, xtwitter = event_social_urls(event)
    links: list[str] = []
    if facebook:
        links.append(
            f'<a class="town-btn" href="{esc(facebook)}" target="_blank" rel="noopener noreferrer">Event on Facebook</a>'
        )
    if xtwitter:
        links.append(
            f'<a class="town-btn" href="{esc(xtwitter)}" target="_blank" rel="noopener noreferrer">Event on X</a>'
        )
    if not links:
        return ""
    inner = "\n      ".join(links)
    return f"""    <div class="share" role="group" aria-label="This event elsewhere">
      {inner}
    </div>"""


def page_script() -> str:
    owner = json.dumps(CONTACT_EMAIL)
    return f"""<script>
(function () {{
  var owner = {owner};
  document.querySelectorAll('[data-share="copy"]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      var url = btn.getAttribute('data-url') || window.location.href;
      var done = function () {{
        var prev = btn.textContent;
        btn.textContent = 'Copied';
        setTimeout(function () {{ btn.textContent = prev; }}, 1600);
      }};
      var fallback = function () {{
        var area = document.createElement('textarea');
        area.value = url;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.left = '-9999px';
        document.body.appendChild(area);
        area.select();
        try {{ document.execCommand('copy'); done(); }} catch (err) {{
          var status = document.getElementById('signup-status');
          if (status) status.textContent = url;
        }}
        document.body.removeChild(area);
      }};
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(url).then(done).catch(fallback);
      }} else {{
        fallback();
      }}
    }});
  }});
  var nativeBtn = document.querySelector('[data-share="native"]');
  if (nativeBtn && navigator.share) {{
    nativeBtn.hidden = false;
    nativeBtn.addEventListener('click', function () {{
      navigator.share({{
        title: document.title,
        text: nativeBtn.getAttribute('data-text') || document.title,
        url: nativeBtn.getAttribute('data-url') || window.location.href
      }}).catch(function () {{}});
    }});
  }}
  var form = document.getElementById('weekend-signup');
  if (!form || form.getAttribute('data-signup-configured') === 'true') return;
  form.addEventListener('submit', function (event) {{
    event.preventDefault();
    var input = form.querySelector('input[name="email"]');
    var email = input && input.value ? input.value.trim() : '';
    var status = document.getElementById('signup-status');
    if (status) {{
      status.textContent = 'Signups are coming soon. Your email app should open so you can ask to be added.';
    }}
    var body = 'Please add this address to the weekly This Weekend in the Pembina Valley email.\\n\\n' + email;
    window.location.href = 'mailto:' + owner + '?subject=' + encodeURIComponent('Add me to the Pembina Valley weekend list') + '&body=' + encodeURIComponent(body);
  }});
}})();
</script>
"""


def render_page(spec: dict[str, str], events: list[dict], today: datetime.date, friday: datetime.date | None, sunday: datetime.date | None) -> str:
    slug = spec["slug"]
    page_url = f"{SITE}/{slug}/"
    count = len(events)
    if count == 0:
        if spec["kind"] == "weekend" and friday and sunday:
            body = (
                f'<p class="empty">Nothing is on the calendar for {esc(format_long(friday))} '
                f"through {esc(format_long(sunday))} yet. This page updates every day.</p>"
            )
        else:
            body = (
                f'<p class="empty">No upcoming events in {esc(spec["town"])} are on the calendar '
                "right now. This page updates every day.</p>"
            )
        count_line = ""
    else:
        noun = "event" if count == 1 else "events"
        count_line = f'<p class="window">{count} upcoming {noun}.</p>'
        body = render_days(events)
    if spec["kind"] == "weekend" and friday and sunday:
        window = (
            f'<p class="window">Showing {esc(format_long(friday))} through '
            f"{esc(format_long(sunday))}. Times follow {WINNIPEG}.</p>"
        )
    else:
        window = ""
    image_alt = "Pembina Valley landscape with a river, prairie, and the words Pembina Valley events"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(spec["title"])}</title>
  <meta name="description" content="{esc(spec["description"])}">
  <link rel="canonical" href="{esc(page_url)}">
  <meta property="og:title" content="{esc(spec["title"])}">
  <meta property="og:description" content="{esc(spec["description"])}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(page_url)}">
  <meta property="og:image" content="{SITE}/og-image.jpg">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="{esc(image_alt)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{esc(spec["title"])}">
  <meta name="twitter:description" content="{esc(spec["description"])}">
  <meta name="twitter:image" content="{SITE}/og-image.jpg">
  <meta name="twitter:image:alt" content="{esc(image_alt)}">
  <meta name="theme-color" content="#0b1220">
  <link rel="icon" href="/logo.png" type="image/png">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&amp;display=swap" rel="stylesheet">
  <style>{PAGE_CSS}</style>
  <link rel="stylesheet" href="/frosted-glass.css?v=1">
</head>
<body>
  <!-- Generated by generate_town_pages.py from events.json. Do not edit by hand. -->
  <header class="logo-header">
    <a href="/"><img src="/logo.png" alt="Pembina Valley Events" class="logo-img"></a>
  </header>
  <main class="wrap">
    {back_link()}
    <nav class="town-nav" aria-label="Towns">
      {place_links(slug)}
    </nav>
    <section class="card">
      <h1>{esc(spec["h1"])}</h1>
      <p class="intro">{esc(spec["intro"])}</p>
      {window}
      {count_line}
      {share_block(page_url, spec["title"])}
      {body}
      <p class="updated">Updated <time datetime="{today.isoformat()}">{esc(format_long(today))}</time>. Only events from today onward are listed.</p>
    </section>
    {signup_block()}
    {back_link()}
  </main>
  <footer class="site-footer">
    <strong>Pembina Valley Events</strong> · Pembina Valley, Manitoba<br>
    Local events, activities, weather, and community connections.
  </footer>
  {page_script()}
</body>
</html>
"""


def render_sitemap(today: datetime.date, event_urls: list[str] | None = None) -> str:
    lastmod = today.isoformat()
    urls = [(f"{SITE}/", "1.0")] + [
        (f"{SITE}/{page['slug']}/", "0.9" if page["kind"] == "weekend" else "0.8")
        for page in PAGES
    ]
    for loc in event_urls or []:
        urls.append((loc, "0.6"))
    body = []
    for loc, priority in urls:
        body.append(
            "  <url>\n"
            f"    <loc>{esc(loc)}</loc>\n"
            f"    <lastmod>{lastmod}</lastmod>\n"
            "    <changefreq>daily</changefreq>\n"
            f"    <priority>{priority}</priority>\n"
            "  </url>"
        )
    joined = "\n".join(body)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{joined}\n"
        "</urlset>\n"
    )


def event_key(event: dict) -> str:
    """Stable page identity.

    Some sources reuse one id for a recurring series. Art Hive, for example,
    publishes winkler-arts-art-hive-483 on several dates. The date, clock, and
    title stay in the key so those dates keep separate pages.
    """
    raw = str(event.get("id") or "").strip()
    date = str(event.get("date") or "")
    clock = clock_portion(clean_text(event.get("time") or "")).strip()
    title = clean_text(event.get("title"))
    link = str(event.get("link") or "")
    if raw:
        return "|".join([raw, date, clock, title])
    return "|".join([title, date, clock, link])


def event_town(event: dict) -> str | None:
    """Town named in the venue. The last mention wins; the city usually trails the street."""
    explicit = str(event.get("town") or "").strip()
    if explicit in TOWN_PATTERNS:
        return explicit
    blob = venue_text(event)
    found: list[tuple[int, str]] = []
    for town, pattern in TOWN_PATTERNS.items():
        match = pattern.search(blob)
        if match:
            found.append((match.start(), town))
    if not found:
        return None
    found.sort()
    return found[-1][1]


def town_page_slug(town: str | None) -> str:
    if not town:
        return ""
    return town.lower().replace(" ", "-")


def slugify(text: str) -> str:
    raw = unicodedata.normalize("NFKD", clean_text(text)).encode("ascii", "ignore").decode()
    raw = raw.lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return raw


def base_slug(event: dict) -> str:
    title = slugify(clean_text(event.get("title")) or "event")[:60].strip("-") or "event"
    day = parse_date(event.get("date"))
    date_part = day.isoformat() if day else "undated"
    town = slugify(event_town(event) or "")
    parts = [title, date_part]
    if town:
        parts.append(town)
    return "-".join(parts)


def assign_slugs(events: list[dict]) -> dict[str, str]:
    """Reuse an id's slug once it has been published. New collisions get -2, -3, …"""
    stored: dict[str, str] = {}
    if SLUGS_PATH.exists():
        try:
            raw = json.loads(SLUGS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                stored = {str(key): str(value) for key, value in raw.items() if value}
        except (json.JSONDecodeError, OSError):
            stored = {}
    used = set(stored.values())
    ordered = sorted(
        events,
        key=lambda event: (
            str(event.get("date") or ""),
            clean_text(event.get("title")).lower(),
            event_key(event),
        ),
    )
    for event in ordered:
        key = event_key(event)
        if key in stored:
            event["_slug"] = stored[key]
            continue
        base = base_slug(event)
        slug = base
        number = 2
        while slug in used:
            slug = f"{base}-{number}"
            number += 1
        stored[key] = slug
        used.add(slug)
        event["_slug"] = slug
    return stored


def clock_portion(time_str: str) -> str:
    if "·" in time_str:
        return time_str.split("·", 1)[0]
    return time_str


def _clock_to_time(hour_text: str, minute_text: str | None, meridiem: str | None) -> datetime.time | None:
    hour = int(hour_text)
    minute = int(minute_text or 0)
    if minute > 59 or hour > 23:
        return None
    label = (meridiem or "").upper()
    if label == "PM" and hour < 12:
        hour += 12
    if label == "AM" and hour == 12:
        hour = 0
    if hour > 23:
        return None
    return datetime.time(hour, minute)


_RANGE_RE = re.compile(
    r"(?P<h1>\d{1,2})(?::(?P<m1>\d{2}))?\s*(?P<p1>AM|PM)?"
    r"\s*(?:–|—|-|to)\s*"
    r"(?P<h2>\d{1,2})(?::(?P<m2>\d{2}))?\s*(?P<p2>AM|PM)?",
    re.I,
)
_ONE_RE = re.compile(r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<p>AM|PM)?", re.I)


def parse_start_end(time_str: str) -> tuple[datetime.time | None, datetime.time | None]:
    """Start and end clocks from the time field, ignoring street ranges like 'Highway 14 - 1'."""
    text = clock_portion(clean_text(time_str))
    match = _RANGE_RE.search(text)
    if match and (match.group("p1") or match.group("p2") or match.group("m1") or match.group("m2")):
        end_meridiem = match.group("p2") or match.group("p1")
        start_meridiem = match.group("p1") or end_meridiem
        start = _clock_to_time(match.group("h1"), match.group("m1"), start_meridiem)
        end = _clock_to_time(match.group("h2"), match.group("m2"), end_meridiem)
        if start and end and end > start:
            return start, end
        if start:
            return start, None
    one = _ONE_RE.search(text)
    if one and (one.group("p") or one.group("m")):
        return _clock_to_time(one.group("h"), one.group("m"), one.group("p")), None
    return None, None


def venue_parts(event: dict) -> tuple[str, str, str | None]:
    """Venue name, street line, and town."""
    when = clean_text(event.get("time") or "")
    place = when.split("·", 1)[1].strip() if "·" in when else ""
    location = clean_text(event.get("location") or "")
    town_names = {name.lower() for name in TOWN_PATTERNS}
    if not place and location and location.lower() not in town_names:
        place = location
    town = event_town(event)
    if not place:
        return "", "", town
    bits = [bit.strip() for bit in place.split(",") if bit.strip()]
    name = bits[0] if bits else place
    street_bits: list[str] = []
    for bit in bits[1:]:
        lowered = bit.lower()
        if lowered in {"manitoba", "mb"}:
            break
        if town and lowered.startswith(town.lower()):
            break
        street_bits.append(bit)
    return name, ", ".join(street_bits), town


def is_online(event: dict) -> bool:
    blob = " ".join([
        clean_text(event.get("title")),
        clean_text(event.get("time")),
        clean_text(event.get("description")),
    ]).lower()
    return any(word in blob for word in ("zoom", "virtual event", "online event", "livestream", "live stream"))


def organizer_name(event: dict) -> str:
    source = clean_text(event.get("source") or "")
    if source.lower() in SKIP_ORGANIZERS:
        return ""
    return source


def manitoba_offset(day: datetime.date) -> datetime.timezone:
    """Official Manitoba time for event JSON-LD stamps.

    Until 8 March 2026 the province used Central Time. From that
    spring-forward onward Manitoba stays on UTC−5 year-round.
    """
    try:
        from zoneinfo import ZoneInfo

        noon = datetime.datetime(day.year, day.month, day.day, 12, 0, tzinfo=ZoneInfo(WINNIPEG))
        offset = noon.utcoffset()
        if offset is not None:
            return datetime.timezone(offset)
    except Exception:
        pass
    if day >= datetime.date(2026, 3, 8):
        hours = -5
    else:
        march = datetime.date(day.year, 3, 8)
        march += datetime.timedelta(days=(6 - march.weekday()) % 7)
        november = datetime.date(day.year, 11, 1)
        november += datetime.timedelta(days=(6 - november.weekday()) % 7)
        hours = -5 if march <= day < november else -6
    return datetime.timezone(datetime.timedelta(hours=hours))


def local_stamp(day: datetime.date, clock: datetime.time) -> str:
    return datetime.datetime.combine(day, clock, tzinfo=manitoba_offset(day)).isoformat()


def event_jsonld(event: dict, page_url: str) -> dict:
    title = clean_text(event.get("title")) or "Untitled event"
    day = parse_date(event.get("date"))
    start_clock, end_clock = parse_start_end(str(event.get("time") or ""))
    venue, street, town = venue_parts(event)
    data: dict = {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": title,
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": (
            "https://schema.org/OnlineEventAttendanceMode"
            if is_online(event)
            else "https://schema.org/OfflineEventAttendanceMode"
        ),
        "url": page_url,
        "image": OG_IMAGE,
    }
    if day and start_clock:
        data["startDate"] = local_stamp(day, start_clock)
    elif day:
        data["startDate"] = day.isoformat()
    if day and end_clock:
        data["endDate"] = local_stamp(day, end_clock)
    description = clean_text(event.get("description") or "")
    if description:
        data["description"] = description
    address: dict = {
        "@type": "PostalAddress",
        "addressRegion": "Manitoba",
        "addressCountry": "CA",
        "addressLocality": town or "Pembina Valley",
    }
    if street:
        address["streetAddress"] = street
    place_name = venue or town or "Pembina Valley"
    data["location"] = {"@type": "Place", "name": place_name, "address": address}
    organizer = organizer_name(event)
    if organizer:
        data["organizer"] = {"@type": "Organization", "name": organizer}
    return data


def jsonld_script(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{payload}</script>'


def event_back_links(town: str | None) -> str:
    links = ['<a class="back-main" href="/#page-activities">← Back to Pembina Valley Events</a>']
    slug = town_page_slug(town)
    if slug:
        links.append(f'<a class="back-main" href="/{slug}/">{esc(town)} events</a>')
    return '<p class="back-row">' + "".join(links) + "</p>"


def render_event_page(event: dict, today: datetime.date, indexable: bool) -> str:
    title = clean_text(event.get("title")) or "Untitled event"
    slug = str(event["_slug"])
    page_url = f"{SITE}/events/{slug}/"
    day = parse_date(event.get("date"))
    when = clean_text(event.get("time") or "")
    description = clean_text(event.get("description") or "")
    venue, _street, town = venue_parts(event)
    start_clock, _end_clock = parse_start_end(when)
    clock_label = clock_portion(when).strip()
    date_label = format_long(day) if day else ""
    town_label = f"{town}, Manitoba" if town else "Pembina Valley, Manitoba"
    bits = [title]
    if date_label:
        bits.append(date_label)
    if clock_label:
        bits.append(clock_label)
    if venue:
        bits.append(venue)
    bits.append(town_label)
    description_meta = clip(". ".join(bits), 160)
    page_title = f"{title} · {town or 'Pembina Valley'}, Manitoba"
    if day:
        page_title = f"{title} · {format_short(day)} · {town or 'Pembina Valley'}"
    image_alt = "Pembina Valley landscape with a river, prairie, and the words Pembina Valley events"
    robots = "" if indexable else '  <meta name="robots" content="noindex">\n'
    rows = []
    if day:
        rows.append(f'<div><dt>Date</dt><dd><time datetime="{day.isoformat()}">{esc(date_label)}</time></dd></div>')
    time_display = clock_portion(when).strip() if "·" in when else when
    if time_display:
        rows.append(f"<div><dt>Time</dt><dd>{esc(time_display)}</dd></div>")
    if venue:
        rows.append(f"<div><dt>Venue</dt><dd>{esc(venue)}</dd></div>")
    rows.append(f"<div><dt>Town</dt><dd>{esc(town_label)}</dd></div>")
    source = clean_text(event.get("source") or "")
    if source:
        rows.append(f"<div><dt>Source</dt><dd>{esc(source)}</dd></div>")
    ticket = safe_url(event.get("link"))
    ticket_html = ""
    if ticket:
        ticket_html = f'<p><a class="town-btn ticket" href="{esc(ticket)}">Tickets and details</a></p>'
    body_html = f'<p class="event-body">{esc(description)}</p>' if description else ""
    nav_slug = town_page_slug(town)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
{robots}  <title>{esc(page_title)}</title>
  <meta name="description" content="{esc(description_meta)}">
  <link rel="canonical" href="{esc(page_url)}">
  <meta property="og:title" content="{esc(page_title)}">
  <meta property="og:description" content="{esc(description_meta)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(page_url)}">
  <meta property="og:image" content="{OG_IMAGE}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="{esc(image_alt)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{esc(page_title)}">
  <meta name="twitter:description" content="{esc(description_meta)}">
  <meta name="twitter:image" content="{OG_IMAGE}">
  <meta name="twitter:image:alt" content="{esc(image_alt)}">
  <meta name="theme-color" content="#0b1220">
  <link rel="icon" href="/logo.png" type="image/png">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&amp;display=swap" rel="stylesheet">
  {jsonld_script(event_jsonld(event, page_url))}
  <style>{PAGE_CSS}</style>
  <link rel="stylesheet" href="/frosted-glass.css?v=1">
</head>
<body>
  <!-- Generated by generate_town_pages.py from events.json. Do not edit by hand. -->
  <header class="logo-header">
    <a href="/"><img src="/logo.png" alt="Pembina Valley Events" class="logo-img"></a>
  </header>
  <main class="wrap">
    {event_back_links(town)}
    <nav class="town-nav" aria-label="Towns">
      {place_links(nav_slug)}
    </nav>
    <section class="card">
      <h1>{esc(title)}</h1>
      <dl class="facts">
        {"".join(rows)}
      </dl>
      {body_html}
      {ticket_html}
      {event_social_block(event)}
    </section>
    {event_back_links(town)}
  </main>
  <footer class="site-footer">
    <strong>Pembina Valley Events</strong> · Pembina Valley, Manitoba<br>
    Local events, activities, weather, and community connections.
  </footer>
  {page_script()}
</body>
</html>
"""


def noindex_retired(active_slugs: set[str]) -> list[Path]:
    """Keep URLs that aged out of events.json, and stop indexing them."""
    changed: list[Path] = []
    if not EVENTS_DIR.exists():
        return changed
    for path in sorted(EVENTS_DIR.glob("*/index.html")):
        if path.parent.name in active_slugs:
            continue
        text = path.read_text(encoding="utf-8")
        if 'name="robots"' in text and "noindex" in text:
            continue
        if "<head>" not in text:
            continue
        text = text.replace("<head>", '<head>\n  <meta name="robots" content="noindex">', 1)
        path.write_text(text, encoding="utf-8")
        changed.append(path)
    return changed


def _self_test() -> None:
    friday, sunday = coming_weekend(datetime.date(2026, 12, 16))  # Wednesday
    assert (friday, sunday) == (datetime.date(2026, 12, 18), datetime.date(2026, 12, 20))
    friday, sunday = coming_weekend(datetime.date(2026, 12, 18))  # Friday
    assert friday == datetime.date(2026, 12, 18) and sunday == datetime.date(2026, 12, 20)
    friday, sunday = coming_weekend(datetime.date(2026, 12, 19))  # Saturday
    assert friday == datetime.date(2026, 12, 18) and sunday == datetime.date(2026, 12, 20)
    friday, sunday = coming_weekend(datetime.date(2026, 12, 20))  # Sunday
    assert sunday == datetime.date(2026, 12, 20)
    friday, sunday = coming_weekend(datetime.date(2026, 12, 21))  # Monday
    assert (friday, sunday) == (datetime.date(2026, 12, 25), datetime.date(2026, 12, 27))
    assert matches_town({"time": "10:00 AM · Morden Alliance Church, 181 15th Street, Morden, Manitoba"}, "Morden")
    assert matches_town({"location": "Morden", "time": "7:00 PM"}, "Morden")
    assert not matches_town({"title": "Winkler Flyers @ Waywayseecappo", "time": "7:30 pm CDT · Waywayseecappo Arena Complex"}, "Winkler")
    assert matches_town({"time": "2:00 PM · Carman 5-Pin Bowl, 120 Main Street S, Carman, MB"}, "Carman")
    assert matches_town({"time": "7:00 PM · Redekop Family Centre, Highway 14, Plum Coulee, Manitoba"}, "Plum Coulee")
    assert not matches_town({"time": "7:00 PM · Winklerite Hall"}, "Winkler")
    assert matches_town({"time": "Aug 13-17 · Winkler & Morden"}, "Winkler")
    assert matches_town({"time": "Aug 13-17 · Winkler & Morden"}, "Morden")
    assert clean_text("Sawatzky&amp;amp;#39;s Furniture &amp;amp;amp; Appliances") == "Sawatzky's Furniture & Appliances"
    past, _, _ = select_events(
        PAGES[0],
        [{"title": "Old", "date": "2026-12-15", "time": "1:00 PM · Winkler Library"}],
        datetime.date(2026, 12, 16),
    )
    assert past == []
    weekend_events, start, end = select_events(
        PAGES[-1],
        [
            {"title": "Thu", "date": "2026-12-17", "time": "1:00 PM · Winkler"},
            {"title": "Fri", "date": "2026-12-18", "time": "1:00 PM · Altona"},
            {"title": "Sun", "date": "2026-12-20", "time": "1:00 PM · Carman"},
            {"title": "Mon", "date": "2026-12-21", "time": "1:00 PM · Morden"},
        ],
        datetime.date(2026, 12, 16),
    )
    assert [event["title"] for event in weekend_events] == ["Fri", "Sun"]
    assert (start, end) == (datetime.date(2026, 12, 18), datetime.date(2026, 12, 20))
    sample = {
        "id": "sample-1",
        "title": "Baby and Me Coffee and Chat",
        "date": "2026-12-16",
        "time": "10:00 AM · Morden Alliance Church, 181 15th Street, Morden, Manitoba",
    }
    assert base_slug(sample) == "baby-and-me-coffee-and-chat-2026-12-16-morden"
    start_clock, end_clock = parse_start_end("7:00 pm - 9:00 pm")
    assert start_clock == datetime.time(19, 0) and end_clock == datetime.time(21, 0)
    start_clock, end_clock = parse_start_end("7:00 PM · Redekop Family Centre, Highway 14 - 1 mile west of Plum Coulee, Plum Coulee, Manitoba")
    assert start_clock == datetime.time(19, 0) and end_clock is None
    assert event_town(sample) == "Morden"
    first, second = {"id": "a", "title": "Same", "date": "2026-12-18", "time": "1:00 PM · Winkler"}, {"id": "b", "title": "Same", "date": "2026-12-18", "time": "2:00 PM · Winkler"}
    saved = SLUGS_PATH
    # assign_slugs reads the real file; use a temp by calling the collision logic directly
    used: set[str] = set()
    for event in (first, second):
        base = base_slug(event)
        slug = base
        number = 2
        while slug in used:
            slug = f"{base}-{number}"
            number += 1
        used.add(slug)
        event["_slug"] = slug
    assert first["_slug"] == "same-2026-12-18-winkler"
    assert second["_slug"] == "same-2026-12-18-winkler-2"
    hive_a = {"id": "winkler-arts-art-hive-483", "title": "Art Hive", "date": "2027-01-22", "time": "1:00 pm - 2:30 pm"}
    hive_b = {"id": "winkler-arts-art-hive-483", "title": "Art Hive", "date": "2027-02-12", "time": "1:00 pm - 2:30 pm"}
    hive_c = {"id": "winkler-arts-art-hive-483", "title": "Art Hive", "date": "2027-02-26", "time": "1:00 pm - 2:30 pm"}
    assert event_key(hive_a) != event_key(hive_b) != event_key(hive_c)
    assert base_slug(hive_a) != base_slug(hive_b) != base_slug(hive_c)
    assert manitoba_offset(datetime.date(2026, 12, 25)).utcoffset(None) == datetime.timedelta(hours=-5)
    assert manitoba_offset(datetime.date(2026, 1, 15)).utcoffset(None) == datetime.timedelta(hours=-6)
    linked = event_jsonld(sample, "https://pembinaevents.ca/events/baby-and-me-coffee-and-chat-2026-12-16-morden/")
    assert linked["@type"] == "Event"
    assert linked["name"] == "Baby and Me Coffee and Chat"
    assert linked["startDate"] == "2026-12-16T10:00:00-05:00"
    assert "endDate" not in linked
    assert linked["eventStatus"] == "https://schema.org/EventScheduled"
    assert linked["location"]["address"]["addressLocality"] == "Morden"
    assert linked["location"]["address"]["addressCountry"] == "CA"
    assert linked["image"] == OG_IMAGE
    assert saved == SLUGS_PATH
    owned = {
        "title": "Market",
        "link": "https://example.com/tickets",
        "description": "See https://www.facebook.com/events/12345 and https://x.com/pembina/status/9",
    }
    assert event_social_urls(owned) == (
        "https://www.facebook.com/events/12345",
        "https://x.com/pembina/status/9",
    )
    assert event_social_urls({"link": "https://facebook.com/sharer/sharer.php?u=https://pembinaevents.ca"}) == ("", "")
    assert event_social_urls({"link": "https://www.pembinavalleyonline.com/events/1"}) == ("", "")
    assert event_social_block({"title": "Quiet"}) == ""
    block = event_social_block(owned)
    assert "Event on Facebook" in block and "Event on X" in block
    assert "Copy link" not in block


def write_text(path: Path, text: str) -> None:
    text = text.replace("\r\n", "\n")
    if not text.endswith("\n"):
        text += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def generate() -> list[Path]:
    """Write town pages, event pages, and sitemap.xml. Returns the paths."""
    _self_test()
    events, _updated = load_events()
    today = winnipeg_today()
    slug_map = assign_slugs(events)
    written: dict[Path, str] = {}
    summary: list[str] = []
    for spec in PAGES:
        chosen, friday, sunday = select_events(spec, events, today)
        path = REPO_DIR / spec["slug"] / "index.html"
        written[path] = render_page(spec, chosen, today, friday, sunday)
        if spec["kind"] == "weekend" and friday and sunday:
            summary.append(f"{spec['slug']}: {len(chosen)} ({friday.isoformat()}..{sunday.isoformat()})")
        else:
            summary.append(f"{spec['slug']}: {len(chosen)}")

    event_urls: list[str] = []
    active_slugs: set[str] = set()
    indexable_count = 0
    past_count = 0
    for event in events:
        day = parse_date(event.get("date"))
        slug = str(event.get("_slug") or "")
        if day is None or not slug:
            continue
        indexable = day >= today
        if slug in active_slugs:
            raise RuntimeError(f"duplicate event slug {slug!r} for {event.get('id')!r} on {event.get('date')}")
        path = EVENTS_DIR / slug / "index.html"
        written[path] = render_event_page(event, today, indexable)
        active_slugs.add(slug)
        if indexable:
            indexable_count += 1
            event_urls.append(f"{SITE}/events/{slug}/")
        else:
            past_count += 1
    written[SITEMAP_PATH] = render_sitemap(today, event_urls)
    written[SLUGS_PATH] = json.dumps(slug_map, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    for path, text in written.items():
        write_text(path, text)
    retired = noindex_retired(active_slugs)
    print(f"generate_town_pages: today {today.isoformat()} ({WINNIPEG})")
    for line in summary:
        print(f"  {line}")
    print(f"  event pages: {indexable_count} upcoming, {past_count} past (noindex, not in sitemap)")
    print(f"  retired urls kept and noindexed: {len(retired)}")
    print(f"  sitemap lastmod {today.isoformat()} ({len(PAGES) + 1 + len(event_urls)} urls)")
    if event_urls:
        print("  sample:", event_urls[0])
        if len(event_urls) > 1:
            print("  sample:", event_urls[1])
    return [*written.keys(), *retired]


def main() -> int:
    try:
        generate()
    except Exception as exc:
        print(f"generate_town_pages FAILED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
