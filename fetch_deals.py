#!/usr/bin/env python3
"""Daily Bargains refresher for pembinaevents.ca (deals.json).

Checks every deal in deals.json:
  - Removes expired deals (valid_until < today in America/Winnipeg).
  - Live-checks each deal's source URL with browser headers:
      * HTTP 404 / 410 -> removes dead deal.
      * HTTP 200 (not a bot challenge) -> updates lastVerified = today.
      * HTTP 403 / 429 / timeout (bot wall, e.g. DoorDash) -> keeps deal
        without faking lastVerified, and records it as bot_walled.
  - Updates top-level 'updated' ONLY when at least one deal was actually
    verified live today or an expired/dead deal was removed.
  - Logs a clear STALE WARNING if nothing could be verified live or any deal
    is older than 14 days without verification.
"""
from __future__ import annotations

import datetime
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from event_common import UA, is_bot_challenge, site_today

REPO_DIR = Path(__file__).resolve().parent
DEALS_JSON = REPO_DIR / "deals.json"
STALE_DAYS = 14


def log(msg: str) -> None:
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[fetch_deals] {ts} {msg}", flush=True)


def check_url(url: str, timeout: int = 20) -> tuple[str, int | None, str]:
    """Return (status_kind, http_code, note).

    status_kind is one of: 'ok', 'dead', 'blocked', 'error'.
    """
    hdrs = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-CA,en-US;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
    }
    try:
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = resp.status
            body = resp.read(32768).decode("utf-8", "replace")
            if code in (404, 410):
                return "dead", code, f"HTTP {code}"
            if is_bot_challenge(body):
                return "blocked", code, "bot challenge"
            return "ok", code, f"HTTP {code}"
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            return "dead", exc.code, f"HTTP {exc.code}"
        if exc.code in (403, 429, 400):
            return "blocked", exc.code, f"HTTP {exc.code}"
        return "error", exc.code, f"HTTP {exc.code}"
    except Exception as exc:
        return "error", None, f"{type(exc).__name__}: {str(exc)[:80]}"


def run() -> int:
    if not DEALS_JSON.exists():
        log(f"ERROR: {DEALS_JSON} not found")
        return 1

    today = site_today()
    today_iso = today.isoformat()
    data = json.loads(DEALS_JSON.read_text(encoding="utf-8"))
    deals = list(data.get("deal_sources") or [])
    kept = []
    removed_expired = 0
    removed_dead = 0
    verified_today = 0
    bot_walled = 0
    errors = 0
    stale_unverified = 0

    for d in deals:
        name = d.get("name", "unnamed")
        valid_until = (d.get("valid_until") or "").strip()
        if valid_until:
            try:
                if datetime.date.fromisoformat(valid_until) < today:
                    log(f"removed expired deal: {name} (valid_until={valid_until})")
                    removed_expired += 1
                    continue
            except ValueError:
                pass

        url = (d.get("url") or "").strip()
        if not url:
            kept.append(d)
            continue

        kind, code, note = check_url(url)
        if kind == "dead":
            log(f"removed dead deal: {name} ({note})")
            removed_dead += 1
            continue
        if kind == "ok":
            d["lastVerified"] = today_iso
            verified_today += 1
            log(f"verified live: {name} ({note})")
        elif kind == "blocked":
            bot_walled += 1
            log(f"kept (bot-walled {note}, lastVerified unchanged={d.get('lastVerified')}): {name}")
        else:
            errors += 1
            log(f"kept (fetch error {note}, lastVerified unchanged={d.get('lastVerified')}): {name}")

        lv = (d.get("lastVerified") or "").strip()
        if lv:
            try:
                if (today - datetime.date.fromisoformat(lv)).days > STALE_DAYS:
                    stale_unverified += 1
            except ValueError:
                pass
        kept.append(d)

    data["deal_sources"] = kept
    actually_refreshed = (verified_today > 0) or (removed_expired > 0) or (removed_dead > 0)
    if actually_refreshed:
        data["updated"] = today_iso

    data["refresh_status"] = {
        "last_run": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "verified_today": verified_today,
        "bot_walled": bot_walled,
        "errors": errors,
        "removed_expired": removed_expired,
        "removed_dead": removed_dead,
        "stale_unverified": stale_unverified,
        "total": len(kept),
        "ok": actually_refreshed,
    }

    tmp = DEALS_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(DEALS_JSON)

    log(
        f"done: total={len(kept)} verified_today={verified_today} bot_walled={bot_walled} "
        f"removed_expired={removed_expired} removed_dead={removed_dead}"
    )
    if not actually_refreshed:
        log("STALE WARNING: deals.json had 0 live verifications and 0 updates today")
    if stale_unverified > 0:
        log(f"STALE WARNING: {stale_unverified} deal(s) have not been verified in >{STALE_DAYS} days")
    return 0


if __name__ == "__main__":
    sys.exit(run())
