#!/usr/bin/env python3
"""Daily Fundraisers refresher for pembinaevents.ca (fundraisers.json).

1. Re-checks every fundraiser URL in fundraisers.json:
   - Removes expired items (valid_until < today in America/Winnipeg).
   - HTTP 404/410 -> removes dead item (unless pinned).
   - GoFundMe HTTP 200 -> parses __NEXT_DATA__ for campaign state/status;
     removes if CLOSED/INACTIVE/DISABLED, otherwise sets lastVerified = today.
   - MealTrain / other HTTP 200 -> verifies live (not closed/404) and sets
     lastVerified = today.
   - HTTP 403/400/timeout (bot wall) -> keeps item without faking lastVerified.
2. Pulls real upcoming fundraiser/charity events from events.json (with
   valid_until = event date so they auto-expire once past).
3. Updates top-level 'updated' ONLY when live verification or discovery ran.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from event_common import UA, is_bot_challenge, site_today

REPO_DIR = Path(__file__).resolve().parent
FUNDRAISERS_JSON = REPO_DIR / "fundraisers.json"
EVENTS_JSON = REPO_DIR / "events.json"

FUNDRAISER_EVENT_RE = re.compile(
    r"\b(?:fundrais\w*|benefit\s+(?:supper|concert|dinner|show|lunch|breakfast)|"
    r"charity\s+(?:supper|dinner|concert|auction|event|marathon)|"
    r"goodwill\s+donation|50/50\s+raffle)\b",
    re.I,
)


def log(msg: str) -> None:
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[fetch_fundraisers] {ts} {msg}", flush=True)


def check_fundraiser_url(url: str, timeout: int = 20) -> tuple[str, str]:
    """Return (kind, note): 'active', 'closed', 'dead', 'blocked', or 'error'."""
    hdrs = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-CA,en-US;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",
        "Upgrade-Insecure-Requests": "1",
    }
    try:
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = resp.status
            html = resp.read(250000).decode("utf-8", "replace")
            if code in (404, 410):
                return "dead", f"HTTP {code}"
            if is_bot_challenge(html):
                return "blocked", "bot challenge"
            if "gofundme.com" in url.lower():
                m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)<\/script>', html, re.S)
                if m:
                    s = m.group(1)
                    if '"state":"CLOSED"' in s or '"state": "CLOSED"' in s or '"donations_enabled":false' in s or '"donations_enabled": false' in s:
                        return "closed", "GoFundMe closed/donations disabled"
                vis = re.sub(r"<script[\s\S]*?<\/script>", "", html)
                vis = re.sub(r"<[^>]+>", " ", vis).lower()
                if "organizer has currently disabled new donations" in vis or "no longer accepting donations" in vis:
                    return "closed", "GoFundMe donations disabled"
                return "active", f"HTTP {code} active"
            vis = re.sub(r"<script[\s\S]*?<\/script>", "", html)
            vis = re.sub(r"<[^>]+>", " ", vis).lower()
            if "this meal train is closed" in vis or "campaign has ended" in vis:
                return "closed", "closed"
            return "active", f"HTTP {code}"
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            return "dead", f"HTTP {exc.code}"
        if exc.code in (400, 403, 429):
            return "blocked", f"HTTP {exc.code}"
        return "error", f"HTTP {exc.code}"
    except Exception as exc:
        return "error", f"{type(exc).__name__}: {str(exc)[:80]}"


def discover_from_events(today: datetime.date, today_iso: str) -> list[dict]:
    if not EVENTS_JSON.exists():
        return []
    try:
        data = json.loads(EVENTS_JSON.read_text(encoding="utf-8"))
        evs = data.get("events", []) if isinstance(data, dict) else data
    except Exception:
        return []
    out = []
    for ev in evs:
        d = (ev.get("date") or "").strip()
        try:
            if datetime.date.fromisoformat(d) < today:
                continue
        except ValueError:
            continue
        title = (ev.get("title") or "").strip()
        desc = (ev.get("description") or "").strip()
        link = (ev.get("link") or "").strip()
        if not title or not link:
            continue
        if not FUNDRAISER_EVENT_RE.search(f"{title} {desc}"):
            continue
        town = (ev.get("town") or "").strip()
        loc = f"{town}, MB" if town else "Pembina Valley, MB"
        out.append({
            "title": title,
            "date": d,
            "time": loc,
            "link": link,
            "description": desc[:260] if desc else f"Community fundraiser event in {loc}.",
            "source": ev.get("source") or "Local Event",
            "category": "charity",
            "valid_until": d,
            "auto_from_events": True,
            "lastVerified": today_iso,
        })
    return out


def run() -> int:
    if not FUNDRAISERS_JSON.exists():
        log(f"ERROR: {FUNDRAISERS_JSON} not found")
        return 1

    today = site_today()
    today_iso = today.isoformat()
    data = json.loads(FUNDRAISERS_JSON.read_text(encoding="utf-8"))
    items = list(data.get("fundraisers") or [])

    kept = []
    seen_links = set()
    verified_today = 0
    bot_walled = 0
    removed_expired = 0
    removed_closed = 0
    errors = 0

    for item in items:
        if item.get("auto_from_events"):
            continue  # refreshed cleanly below from current events.json
        title = item.get("title", "unnamed")
        vu = (item.get("valid_until") or "").strip()
        if vu:
            try:
                if datetime.date.fromisoformat(vu) < today:
                    log(f"removed expired fundraiser: {title} (valid_until={vu})")
                    removed_expired += 1
                    continue
            except ValueError:
                pass

        link = (item.get("link") or "").strip()
        if not link:
            continue
        kind, note = check_fundraiser_url(link)
        if kind in ("dead", "closed") and not item.get("pinned"):
            log(f"removed {kind} fundraiser: {title} ({note})")
            removed_closed += 1
            continue
        if kind == "active":
            item["lastVerified"] = today_iso
            verified_today += 1
            log(f"verified active: {title} ({note})")
        elif kind == "blocked":
            bot_walled += 1
            log(f"kept (bot-walled {note}, lastVerified unchanged={item.get('lastVerified')}): {title}")
        else:
            errors += 1
            log(f"kept (fetch error {note}): {title}")

        seen_links.add(link.lower())
        kept.append(item)

    discovered = discover_from_events(today, today_iso)
    added_events = 0
    for ev_fr in discovered:
        if ev_fr["link"].lower() not in seen_links:
            seen_links.add(ev_fr["link"].lower())
            kept.append(ev_fr)
            added_events += 1
            log(f"added upcoming fundraiser event: {ev_fr['date']} | {ev_fr['title']}")

    data["fundraisers"] = kept
    actually_refreshed = (verified_today > 0) or (added_events > 0) or (removed_expired > 0) or (removed_closed > 0)
    if actually_refreshed:
        data["updated"] = today_iso
    data["refresh_status"] = {
        "last_run": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "verified_today": verified_today,
        "bot_walled": bot_walled,
        "errors": errors,
        "removed_expired": removed_expired,
        "removed_closed": removed_closed,
        "from_events": added_events,
        "total": len(kept),
        "ok": actually_refreshed,
    }

    tmp = FUNDRAISERS_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(FUNDRAISERS_JSON)

    log(
        f"done: total={len(kept)} verified_today={verified_today} from_events={added_events} "
        f"bot_walled={bot_walled} removed_expired={removed_expired} removed_closed={removed_closed}"
    )
    if not actually_refreshed:
        log("STALE WARNING: fundraisers.json had 0 live verifications today")
    return 0


if __name__ == "__main__":
    sys.exit(run())
