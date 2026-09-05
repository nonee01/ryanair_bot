"""Browser-backed fetch for the flight detail the fast HTTP path can't get.

cli.py's plain requests.Session() call to /api/booking/v4/en-ie/availability
gets a 409 "Availability declined" on every route, including Ryanair's own
busiest ones (DUB-STN) -- confirmed live, so it isn't a params or route
problem. A real (even headless) browser hitting the exact same endpoint gets
200, because Ryanair's edge is fingerprinting the client, not just checking
the request shape.

It's not just "any request from a real browser" either: calling fetch()
against the same URL from inside the loaded page (page.evaluate) also gets
409, at any flex-window size -- confirmed live. Only a genuine page
navigation, where Ryanair's own bundled JS makes the call as part of loading
search results, gets through. So there's no way to ask for many dates in one
request; each date costs one real navigation.

What IS avoidable is relaunching Chromium per date -- that's most of the
cost. One browser launch is ~7-8s; a navigation in an already-warm context is
~3s. So fetch_batch reuses a single context across every date in the batch
and only pays the launch cost once.

A persistent profile is used (not because login is required here; the
public search needs none) because a fresh, cookie-less profile is a
stronger bot signal than one with normal browsing history, and it matches
the pattern this house already uses for markoub.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable, Optional

PROFILE_DIR = Path.home() / ".ryanair_bot" / "browser-profile"


def _search_url(origin: str, destination: str, date_out: str) -> str:
    return (
        "https://www.ryanair.com/ma/en/trip/flights/select"
        f"?adults=1&teens=0&children=0&infants=0&dateOut={date_out}"
        f"&originIata={origin}&destinationIata={destination}"
        "&isConnectedFlight=false&discount=0&promoCode=&isReturn=false"
    )


def _is_availability_response(resp) -> bool:
    return "availability" in resp.url and "sonar" not in resp.url


def _block_heavy_assets(route):
    """Images/fonts/media/css are dead weight for what this needs -- the
    page never has to look right, it only has to run its own JS far enough
    to make the availability call. Scripts, XHR and fetch all pass through
    untouched: that's the exact request pattern Ryanair's detection is
    watching, and narrowing it is what makes this reliable, not risky."""
    if route.request.resource_type in ("image", "media", "font", "stylesheet"):
        route.abort()
    else:
        route.continue_()


def _goto_and_capture(page, url: str, timeout_ms: int) -> Optional[dict[str, Any]]:
    """Navigate and capture the availability response directly, rather than
    waiting for the whole page's network graph to go quiet (networkidle)
    and hoping the response we wanted already arrived somewhere in there.
    wait_until="commit" only waits for navigation to start -- correct here
    because what actually blocks us is the response, not page load."""
    try:
        with page.expect_response(_is_availability_response, timeout=timeout_ms) as info:
            page.goto(url, wait_until="commit", timeout=timeout_ms)
        resp = info.value
        if "json" in resp.headers.get("content-type", ""):
            return resp.json()
    except Exception:
        pass
    return None


def fetch_availability(origin: str, destination: str, date_out: str,
                        timeout_ms: int = 30000, attempts: int = 2) -> Optional[dict[str, Any]]:
    """One date, one throwaway browser. Fine for a single lookup; use
    fetch_batch for more than a couple of dates, it reuses the browser."""
    from playwright.sync_api import sync_playwright

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    url = _search_url(origin, destination, date_out)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(PROFILE_DIR), headless=True)
        try:
            page = ctx.new_page()
            page.route("**/*", _block_heavy_assets)
            for _ in range(attempts):
                result = _goto_and_capture(page, url, timeout_ms)
                if result is not None:
                    return result
            return None
        finally:
            ctx.close()


def fetch_batch(origin: str, destination: str, dates: list[str],
                 timeout_ms: int = 20000, attempts: int = 2,
                 on_progress: Optional[Callable[[str, bool], None]] = None
                 ) -> dict[str, Optional[dict[str, Any]]]:
    """Availability for many dates, one browser launch total.

    Returns {date: availability_or_None} -- a None for one date doesn't
    abort the rest; a Ryanair hiccup on one lookup shouldn't cost you the
    other seventeen. on_progress(date, ok), if given, is called after each
    date so a caller can show something while this runs (it takes real
    seconds per date, there is no way around a human-visible wait here).
    """
    from playwright.sync_api import sync_playwright

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    out: dict[str, Optional[dict[str, Any]]] = {}

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(PROFILE_DIR), headless=True)
        try:
            page = ctx.new_page()
            page.route("**/*", _block_heavy_assets)
            for date_out in dates:
                url = _search_url(origin, destination, date_out)
                result = None
                for _ in range(attempts):
                    result = _goto_and_capture(page, url, timeout_ms)
                    if result is not None:
                        break
                out[date_out] = result
                if on_progress:
                    on_progress(date_out, result is not None)
        finally:
            ctx.close()

    return out


def flights_for_date(availability: dict[str, Any], date_out: str) -> list[dict[str, Any]]:
    """Pull just the flight list for one date out of the availability blob."""
    for trip in availability.get("trips", []):
        for d in trip.get("dates", []):
            if d.get("dateOut", "").startswith(date_out):
                return d.get("flights", [])
    return []
