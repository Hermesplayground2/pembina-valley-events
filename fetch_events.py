#!/usr/bin/env python3
"""
fetch_events.py — daily auto-fetch of Pembina Valley events.

Pulls from pembinavalleyonline.com/events (the only source that returns
real HTML; morden.ca / winklerchamber.com / visitwinkler.ca are 403/empty).

Outputs events.json into the pembina-clone repo root.  Served by GitHub
Pages at https://pembinaevents.ca/events.json and loaded at runtime by
app.js (merged with the in-code EVENTS array).

Filter (per user values — common sense, fact, reality; Bible true; kids-friendly):
  - Pride     → drop (ideological)
  - Bingo     → drop (gambling)
  - Farmers Market → drop (not an actual event)
  - Council Meeting → drop (civic, not kids-friendly)
  - Everything else passes.

Reliable:
  - Parses each page independently (no concatenated-blob split bugs).
  - Event matching is order-independent (href and class can appear in any order).
  - Walks pagination even when pages repeat or skip dates.
  - On any failure the previous events.json is untouched.
  - Atomic write via temp file + rename.
  - Rejects files < 500 bytes (likely failed parse) and restores previous.
  - Skips commit/push when content is byte-identical to what is already committed.
  - Pass --no-publish to write events.json without committing.
"""

from __future__ import annotations
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

from event_common import DROP_TERMS as COMMON_DROP_TERMS, window_end
from event_common import finalize_events, should_keep as common_should_keep

REPO_DIR = Path(__file__).resolve().parent
EVENTS_JSON = REPO_DIR / "events.json"
LOG_PREFIX = "[fetch_events]"


def site_today() -> datetime.date:
    """Today's date in the EVENT SITE's local timezone (Manitoba).

    The cloud VM runs on UTC, which is 5-6 hours AHEAD of the Pembina Valley.
    Anchoring the window to the host date there makes the current day's events
    look like they are in the past every evening, so the fetcher reports 0
    events and the daily crawl stops on page 1. Use the events' own timezone.
    """
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("America/Winnipeg")).date()
    except Exception:
        # No tzdata available: Manitoba is UTC-6 (CST) / UTC-5 (CDT).
        # Approximate DST with the US rule so the date is still right.
        utc = datetime.datetime.now(datetime.timezone.utc)
        y = utc.year
        mar = datetime.datetime(y, 3, 8, tzinfo=datetime.timezone.utc)
        mar += datetime.timedelta(days=(6 - mar.weekday()) % 7)   # 2nd Sunday
        nov = datetime.datetime(y, 11, 1, tzinfo=datetime.timezone.utc)
        nov += datetime.timedelta(days=(6 - nov.weekday()) % 7)   # 1st Sunday
        offset = -5 if mar <= utc < nov else -6
        return (utc + datetime.timedelta(hours=offset)).date()

# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------

DROP_TERMS = list(COMMON_DROP_TERMS)


def should_keep(event: dict[str, Any]) -> bool:
    return common_should_keep(event)


# HTML entity decoder — turns &#39; → ', &amp; → &, etc.
try:
    import html as _html_mod
    unescape = _html_mod.unescape
except ImportError:
    def unescape(text: str) -> str:
        return text


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def fetch_page(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-CA,en-US;q=0.9,en;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("utf-8", errors="replace")


def fetch_page_polite(url: str, max_retries: int = 3) -> str:
    """Fetch with a polite delay and backoff on 403/429 rate limiting.

    The source starts returning 403 after ~30 rapid page requests; spacing
    the requests out (and backing off hard when blocked) lets a run walk
    deeper into the calendar instead of stopping at the first block.
    """
    import time
    delay = 1.5
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            time.sleep(delay)
            return fetch_page(url)
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (403, 429):
                # Rate limited — back off and retry
                delay = min(delay * 4, 60)
                log(f"rate limited ({exc.code}) on {url} — backing off {delay:.0f}s")
                continue
            raise
        except Exception as exc:
            last_exc = exc
            delay = min(delay * 2, 30)
            continue
    if last_exc:
        raise last_exc
    raise RuntimeError(f"fetch failed: {url}")


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

# Match <a> tags and capture attributes + inner HTML.  Attribute order
# in the HTML is href-first, so a fixed-order regex fails — this one
# captures the full attribute string and we filter afterward.
A_TAG_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)

# Day-block header: captures the full date string inside <h2>.
DAY_HEADER_RE = re.compile(
    r"<div class=\"day\">\s*<h2>(.*?)</h2>", re.S
)

TITLE_RE = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S)
TIME_RE = re.compile(r"<p>\s*(\d{1,2}(?::\d{2})?\s*(?:AM|PM)?)\s*</p>", re.I)
LOCATION_RE = re.compile(
    r'<div[^>]*id="location"[^>]*>\s*<p>(.*?)</p>', re.S
)

# Description: real event text lives in the article-body <p> tags.
ARTICLE_BODY_RE = re.compile(r'<div class="article-body">(.*?)</div>\s*<div class="', re.S)
DESC_P_RE = re.compile(r'<p>(.*?)</p>', re.S)

def _extract_description(html: str) -> str:
    """Pull the human-readable description from an event page's article-body."""
    m = ARTICLE_BODY_RE.search(html)
    if not m:
        return ""
    body = m.group(1)
    # Drop the event-info block (Location heading + address + map embed) so the
    # address paragraph does not leak into the description text.
    body = re.sub(r'<div class="event-info">[\s\S]*?</div>\s*</div>', '', body, flags=re.S)
    parts: list[str] = []
    for pm in DESC_P_RE.finditer(body):
        raw = pm.group(1)
        # Skip ad injection <p> blocks.
        if "gpt-ad" in raw.lower():
            continue
        clean = _clean_text(raw)
        if not clean:
            continue
        # Skip location-only paragraphs (the map <p> repeats the address).
        if clean.lower() in ("location",):
            continue
        parts.append(clean)
    return " ".join(parts)


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


def _clean_text(text: str) -> str:
    text = _strip_tags(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _parse_date(text: str) -> datetime.date | None:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    for fmt in (
        "%A, %B %d, %Y",
        "%A, %B %d %Y",
        "%a, %b %d, %Y",
        "%A, %B %d,%Y",
    ):
        try:
            return datetime.datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def iter_event_wraps(body: str):
    """
    Yield (href, inner_html) for each <a> that has class="event-wrap"
    and an href starting with /events/.  Order-independent.
    """
    for m in A_TAG_RE.finditer(body):
        attrs = m.group(1)
        if 'class="event-wrap"' not in attrs:
            continue
        href_m = re.search(r'href="([^"]+)"', attrs)
        if not href_m:
            continue
        href = href_m.group(1)
        if not href.startswith("/events/"):
            continue
        yield href, m.group(2)


def parse_single_page(html: str, max_age_days: int = 14, fetch_details: bool = True) -> list[dict[str, Any]]:
    """
    Parse ONE page.  Returns events whose dates fall within `max_age_days`
    of today.
    """
    events: list[dict[str, Any]] = []
    today = site_today()
    window_end = today + datetime.timedelta(days=max_age_days)
    seen_ids: set[str] = set()

    # Split on day headers to get (header, body) pairs.
    parts = DAY_HEADER_RE.split(html)
    for i in range(1, len(parts), 2):
        header_text = parts[i]
        body = parts[i + 1] if i + 1 < len(parts) else ""

        day_date = _parse_date(header_text)
        if day_date is None:
            continue
        if day_date < today:
            continue
        if day_date > window_end:
            continue

        for href, inner in iter_event_wraps(body):
            link_match = re.search(r"/events/(\d+)", href)
            event_id = f"/events/{link_match.group(1)}" if link_match else href
            if event_id in seen_ids:
                continue
            seen_ids.add(event_id)

            title_m = TITLE_RE.search(inner)
            title = unescape(_clean_text(title_m.group(1))) if title_m else ""

            time_m = TIME_RE.search(inner)
            time_str = time_m.group(1).strip() if time_m else ""

            loc_m = LOCATION_RE.search(inner)
            location = unescape(_clean_text(loc_m.group(1))) if loc_m else ""

            time_display = f"{time_str} · {location}" if location else time_str

            description = ""
            if fetch_details:
                try:
                    page_html = fetch_page(f"https://www.pembinavalleyonline.com{event_id}")
                    description = _extract_description(page_html)
                except Exception:
                    description = ""

            events.append({
                "id": event_id,
                "title": title,
                "time": time_display,
                "date": day_date.isoformat(),
                "link": f"https://www.pembinavalleyonline.com{event_id}",
                "source": "pembinavalleyonline.com",
                "description": description,
                "location": location,
            })

    events.sort(key=lambda e: (e["date"], e["time"]))
    return events


def fetch_events(max_days: int = 14, max_pages: int = 30) -> list[dict[str, Any]]:
    """
    Fetch up to `max_pages` pages, parse each, return events in the
    next `max_days`.

    Pembina Valley Online pagination repeats earlier days and sometimes
    skips a date, so the crawl keeps going after a duplicate page and does
    not stop just because one page reached the end of the window.
    """
    listings: list[dict[str, Any]] = []
    today = site_today()
    window_end = today + datetime.timedelta(days=max_days)
    seen_ids: set[str] = set()
    pages_fetched = 0
    empty_streak = 0
    failed_pages = 0
    latest_seen: datetime.date | None = None

    for page in range(1, max_pages + 1):
        url = f"https://www.pembinavalleyonline.com/events?page={page}"
        try:
            html = fetch_page_polite(url)
        except Exception as exc:
            failed_pages += 1
            log(f"fetch page {page} failed: {exc}")
            empty_streak += 1
            if empty_streak >= 4:
                log("4 consecutive failed/duplicate pages — stopping")
                break
            continue

        pages_fetched += 1
        page_events = parse_single_page(html, max_age_days=max_days, fetch_details=False)
        headers = [_parse_date(h) for h in DAY_HEADER_RE.findall(html)]
        header_dates = [d for d in headers if d is not None]
        if header_dates:
            page_latest = max(header_dates)
            latest_seen = page_latest if latest_seen is None else max(latest_seen, page_latest)
        log(f"page {page}: {len(page_events)} events in window")

        new_count = 0
        for event in page_events:
            if event["id"] in seen_ids:
                continue
            seen_ids.add(event["id"])
            listings.append(event)
            new_count += 1

        if not header_dates and not page_events:
            log(f"page {page}: empty page — end of pagination")
            break

        if new_count == 0:
            empty_streak += 1
            log(f"page {page}: no new events (streak {empty_streak}/4)")
            # Keep walking past repeats. Stop only after a streak, and only
            # once the crawl has already seen dates at or beyond the window.
            if empty_streak >= 4 and latest_seen and latest_seen >= window_end:
                log("repeated pages after the window — stopping")
                break
            if empty_streak >= 6:
                log("6 consecutive pages with no new events — stopping")
                break
            continue
        empty_streak = 0

    log(f"listing crawl: {pages_fetched} pages, {len(listings)} unique events, {failed_pages} failed pages")

    all_events: list[dict[str, Any]] = []
    for event in listings:
        description = ""
        try:
            page_html = fetch_page_polite(
                f"https://www.pembinavalleyonline.com{event['id']}",
                max_retries=2,
            )
            description = _extract_description(page_html)
        except Exception:
            description = ""
        event = dict(event)
        event["description"] = description
        all_events.append(event)

    all_events.sort(key=lambda e: (e["date"], e["time"]))
    log(f"fetched {pages_fetched} pages, {len(all_events)} unique events")
    return all_events


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------

def load_existing() -> dict[str, Any] | None:
    if not EVENTS_JSON.exists():
        return None
    try:
        with EVENTS_JSON.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError):
        return None


def write_json(data: dict[str, Any]) -> bool:
    try:
        fd, tmp_path = tempfile.mkstemp(
            suffix=".tmp", prefix="events", dir=REPO_DIR
        )
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_path, EVENTS_JSON)
        return True
    except OSError as exc:
        log(f"write failed: {exc}")
        return False


def file_changed_since_commit(path: Path) -> bool:
    try:
        result = subprocess.run(
            ["git", "diff", "--quiet", "HEAD", "--", str(path)],
            cwd=REPO_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return result.returncode != 0
    except Exception:
        return True


def path_changed_since_commit(path: Path) -> bool:
    """True when a generated file is new, edited, or deleted.

    git diff misses untracked HTML on the first restore, so this uses
    git status instead.
    """
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain", "--", str(path)],
            cwd=REPO_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        return bool(result.stdout.strip())
    except Exception:
        return True


# ---------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------

def git_commit_push(paths: list[Path], message: str) -> bool:
    try:
        subprocess.run(
            ["git", "add", "--renormalize", *[str(path) for path in paths]],
            cwd=REPO_DIR, check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "commit", "-m", message],
            cwd=REPO_DIR, check=True, capture_output=True,
        )
        # Push the current branch (main) with the fresh data.
        subprocess.run(
            ["git", "push", "origin", "HEAD:main"],
            cwd=REPO_DIR, check=True, capture_output=True,
        )
        # Mirror HEAD onto gh-pages so the live site gets the same data.
        subprocess.run(
            ["git", "push", "--force", "origin", "HEAD:gh-pages"],
            cwd=REPO_DIR, check=True, capture_output=True,
        )
        return True
    except subprocess.CalledProcessError as exc:
        log(f"git failed: {exc}")
        if exc.stderr:
            log(f"stderr: {exc.stderr.decode(errors='replace')[:500]}")
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def log(msg: str) -> None:
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"{LOG_PREFIX} {ts} {msg}", flush=True)


def _load_previous_events() -> list[dict[str, Any]]:
    """Read previously published events (local events.json or origin/main) for carry-forward."""
    for loader in (
        lambda: EVENTS_JSON.read_text(encoding="utf-8") if EVENTS_JSON.exists() else "",
        lambda: subprocess.check_output(
            ["git", "show", "origin/main:events.json"],
            cwd=REPO_DIR, stderr=subprocess.DEVNULL
        ).decode("utf-8", "replace"),
    ):
        try:
            raw = loader()
            if not raw:
                continue
            data = json.loads(raw)
            evs = data.get("events", []) if isinstance(data, dict) else data
            if isinstance(evs, list) and evs:
                return evs
        except Exception:
            continue
    return []


def run(publish: bool = True) -> int:
    log("start")
    prev_events = _load_previous_events()
    source_status: dict[str, str] = {}

    raw_events: list[dict[str, Any]] = []
    try:
        log("fetching pages")
        raw_events = fetch_events(max_days=60, max_pages=60)
        log(f"pembinavalleyonline.com: {len(raw_events)} event(s) in window")
        source_status["pembinavalleyonline.com"] = "ok" if raw_events else "failed: 0 events returned"
    except Exception as exc:
        log(f"pembinavalleyonline.com crawl failed: {exc!r} — continuing with other sources")
        raw_events = []
        source_status["pembinavalleyonline.com"] = f"failed: {type(exc).__name__}: {str(exc)[:120]}"

    kept = list(raw_events)

    # Curated local events the crawlers do not carry (City of Morden rec
    # programs). Merged so they survive every crawl.
    from manual_events import merge as merge_manual
    _before = len(kept)
    kept = merge_manual(kept)
    log(f"local_curation: added {len(kept) - _before} event(s)")

    source_status["manual_events"] = "ok"
    from fetch_extra_sources import SOURCE_COUNTS, SOURCE_STATUS, merge as merge_extra
    _before = len(kept)
    try:
        kept = merge_extra(kept)
    except Exception as exc:
        log(f"extra sources merge failed: {exc!r} — keeping events already collected")
    log(f"extra sources added {len(kept) - _before} row(s) before dedupe")
    for name, count in SOURCE_COUNTS.items():
        st = SOURCE_STATUS.get(name, "ok")
        source_status[name] = st
        log(f"  source count: {name} = {count} ({st})")

    # Carry forward still-future events from any source that failed this run
    failed_sources = {s for s, st in source_status.items() if st.startswith("failed:")}
    if failed_sources and prev_events:
        today_iso = site_today().isoformat()
        end_iso = window_end().isoformat()
        carried: dict[str, int] = {}
        for ev in prev_events:
            src = ev.get("source") or ""
            d = str(ev.get("date") or "")
            if src in failed_sources and today_iso <= d <= end_iso:
                kept.append(ev)
                carried[src] = carried.get(src, 0) + 1
        for src, n in carried.items():
            log(f"  CARRY-FORWARD: preserved {n} future event(s) for failed source '{src}'")

    kept, stats = finalize_events(kept)
    log(
        "finalize: "
        f"input={stats['input']} kept={stats['output']} "
        f"filter={stats['dropped_filter']} region={stats['dropped_region']} "
        f"notice={stats['dropped_notice']} window={stats['dropped_window']} "
        f"deduped={stats['deduped']}"
    )

    if not kept:
        log("no events collected — keeping previous events.json")
        return 1

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    output: dict[str, Any] = {
        "last_updated": now_iso,
        "generated_by": "fetch_events.py",
        "source": "pembinavalleyonline.com/events",
        "filter": {"drop_terms": DROP_TERMS},
        "source_status": source_status,
        "events": kept,
    }

    if not write_json(output):
        log("FAILED to write events.json — keeping previous")
        return 1

    new_size = EVENTS_JSON.stat().st_size
    log(f"wrote events.json ({new_size} bytes, {len(kept)} events)")

    if new_size < 500:
        log(f"WARNING: events.json is only {new_size} bytes — restoring previous")
        try:
            subprocess.run(
                ["git", "checkout", "HEAD", "--", str(EVENTS_JSON)],
                cwd=REPO_DIR, check=True, capture_output=True,
            )
        except Exception:
            pass
        return 1

    # Town, weekend, and event HTML are generated from the file just written.
    # A failure here must not block the events.json publish.
    page_paths: list[Path] = []
    try:
        import generate_town_pages
        page_paths = generate_town_pages.generate()
    except Exception as exc:
        log(f"town page generation failed: {exc} — events.json will still publish")

    if not publish:
        log("(--no-publish) wrote events.json and pages locally; skipping git")
        return 0

    publish_paths = [EVENTS_JSON, *page_paths]
    events_changed = file_changed_since_commit(EVENTS_JSON)
    pages_changed = any(path_changed_since_commit(path) for path in page_paths)
    if not events_changed and not pages_changed:
        log("no change vs committed — skipping commit/push")
        return 0

    if events_changed:
        msg = (
            f"auto: update events.json ({len(kept)} events, "
            f"{site_today().isoformat()})"
        )
    else:
        msg = f"auto: refresh town pages ({site_today().isoformat()})"
    log("committing and pushing")
    if not git_commit_push(publish_paths, msg):
        log("git commit/push FAILED — events.json written locally, not pushed")
        return 1

    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(run(publish="--no-publish" not in sys.argv))
