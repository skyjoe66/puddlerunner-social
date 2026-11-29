"""Build a live city forecast post from PuddleRunner's own planner.

The numbers come straight from https://puddlerunner.com/api/weather, the same
endpoint the site uses, so the post shows the planner's real best window.
Requests identify themselves (USER_AGENT and CLIENT_HEADER) so the site can
leave them out of its usage counts.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import urlencode

import requests

SITE = "https://puddlerunner.com/"
API = f"{SITE}api/weather"
USER_AGENT = "PuddleRunnerSocialBot/1.0 (+https://github.com/skyjoe66/puddlerunner-social)"
CLIENT_HEADER = {"X-PuddleRunner-Client": "social-bot"}

DISTANCE_MILES = 5
PACE = "10:00"            # minutes:seconds per mile, the site's default
PACE_DECIMAL = "10.00"

# Downtown points, rounded to two decimals like the site does. Order is the rotation.
CITIES: list[dict[str, Any]] = [
    {"key": "nyc", "name": "New York City", "lat": 40.78, "lon": -73.97, "tag": "#NYCRunning"},
    {"key": "chicago", "name": "Chicago", "lat": 41.88, "lon": -87.62, "tag": "#ChicagoRunning"},
    {"key": "la", "name": "Los Angeles", "lat": 34.05, "lon": -118.24, "tag": "#LARunning"},
    {"key": "boston", "name": "Boston", "lat": 42.36, "lon": -71.06, "tag": "#BostonRunning"},
    {"key": "houston", "name": "Houston", "lat": 29.76, "lon": -95.37, "tag": "#HoustonRunning"},
    {"key": "seattle", "name": "Seattle", "lat": 47.61, "lon": -122.33, "tag": "#SeattleRunning"},
    {"key": "philadelphia", "name": "Philadelphia", "lat": 39.95, "lon": -75.17, "tag": "#PhillyRunning"},
    {"key": "denver", "name": "Denver", "lat": 39.74, "lon": -104.99, "tag": "#DenverRunning"},
    {"key": "atlanta", "name": "Atlanta", "lat": 33.75, "lon": -84.39, "tag": "#AtlantaRunning"},
    {"key": "dc", "name": "Washington, DC", "lat": 38.89, "lon": -77.04, "tag": "#DCRunning"},
    {"key": "phoenix", "name": "Phoenix", "lat": 33.45, "lon": -112.07, "tag": "#PhoenixRunning"},
    {"key": "dallas", "name": "Dallas", "lat": 32.78, "lon": -96.80, "tag": "#DallasRunning"},
]


class LiveError(RuntimeError):
    """Raised when a live post cannot be built; the caller falls back to the bank."""


def fetch_plan(city: dict[str, Any]) -> dict[str, Any]:
    """Return the site's plan for a 5-mile run today in this city."""
    params = {"lat": city["lat"], "lon": city["lon"], "distance": DISTANCE_MILES, "pace": PACE_DECIMAL,
              "exposure": "park", "mode": "today", "earliest": "06:00", "latest": "20:00"}
    try:
        resp = requests.get(API, params=params, timeout=45,
                            headers={"User-Agent": USER_AGENT, "Accept": "application/json", **CLIENT_HEADER})
    except requests.RequestException as exc:
        raise LiveError(f"API unreachable: {exc}") from exc
    if resp.status_code != 200:
        raise LiveError(f"API returned HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def _clock(iso: str) -> str:
    """Format an ISO time as '2:30 PM'."""
    return datetime.fromisoformat(iso).strftime("%-I:%M %p")


def _sky(data: dict[str, Any], start_iso: str) -> str:
    """Return the hourly sky wording at the window start, if the forecast has it."""
    start = datetime.fromisoformat(start_iso)
    for hour in data.get("hourly") or []:
        try:
            begin, end = datetime.fromisoformat(hour["time"]), datetime.fromisoformat(hour["end_time"])
        except (KeyError, TypeError, ValueError):
            continue
        if begin <= start < end and hour.get("short_forecast"):
            return str(hour["short_forecast"]).lower()
    return ""


def _conditions(window: dict[str, Any]) -> str:
    """One line of numbers for a window: temperature, wind, rain chance."""
    low, high = window.get("temp_min"), window.get("temp_max")
    parts = []
    if low is not None and high is not None:
        parts.append(f"{round(low)}°F" if round(low) == round(high) else f"{round(low)}–{round(high)}°F")
    if window.get("wind_max") is not None:
        parts.append(f"wind up to {round(window['wind_max'])} mph")
    if window.get("precip_max") is not None:
        parts.append(f"{round(window['precip_max'])}% rain chance")
    return ", ".join(parts)


def _card_line(window: dict[str, Any], sky: str) -> str:
    """Short conditions line for the card, sized to read on a phone."""
    low, high = window.get("temp_min"), window.get("temp_max")
    parts = []
    if low is not None and high is not None:
        parts.append(f"{round(high)}°F" if round(low) == round(high) else f"{round(low)}–{round(high)}°F")
    if sky:
        parts.append(sky)
    if window.get("wind_max") is not None:
        parts.append(f"wind {round(window['wind_max'])} mph")
    if window.get("precip_max") is not None:
        parts.append(f"{round(window['precip_max'])}% rain")
    return " · ".join(parts)


def _card_tiles(window: dict[str, Any], sky: str) -> list[dict[str, str]]:
    """Label and value pairs shown as large tiles on the card."""
    tiles = []
    low, high = window.get("temp_min"), window.get("temp_max")
    if low is not None and high is not None:
        tiles.append({"label": "Temp", "value": f"{round(high)}°F" if round(low) == round(high)
                      else f"{round(low)}–{round(high)}°F"})
    if sky:
        tiles.append({"label": "Sky", "value": sky.capitalize()})
    if window.get("wind_max") is not None:
        tiles.append({"label": "Wind", "value": f"{round(window['wind_max'])} mph"})
    if window.get("precip_max") is not None:
        tiles.append({"label": "Rain chance", "value": f"{round(window['precip_max'])}%"})
    return tiles[:4]


def _first_reason(window: dict[str, Any]) -> str:
    """The planner's top reason for a window, trimmed to its first clause."""
    for reason in window.get("reasons") or []:
        text = reason.get("text") if isinstance(reason, dict) else str(reason)
        if text:
            clause = text.split(";")[0].rstrip(".")
            # Plain wording for a social post: no forecaster jargon, no second colon after "different story:".
            return clause.replace(", beyond civil twilight", "").replace(": ", ", ")
    return ""


def plan_link(city: dict[str, Any], post_id: str, run_date: str = "") -> str:
    """Deep link that opens this exact plan on the site, with campaign tags.

    With run_date (YYYY-MM-DD) the link opens that date's plan instead of today's.
    """
    query = {"lat": city["lat"], "lon": city["lon"], "distance": DISTANCE_MILES, "pace": PACE,
             "mode": "date" if run_date else "today"}
    if run_date:
        query["date"] = run_date
    query.update({"utm_source": "x", "utm_medium": "social", "utm_campaign": "live", "utm_content": post_id})
    return f"{SITE}?{urlencode(query)}"


def build(city: dict[str, Any], data: dict[str, Any], day: str, when: str = "today") -> dict[str, Any]:
    """Turn a plan into a post dict shaped like the ones in posts.yaml.

    when="tomorrow" uses the plan's second day, for posts made in the evening
    when today's start times have mostly passed. The post id and link then use
    that day's date and the wording names the weekday.
    """
    planner = data.get("planner") or {}
    days = planner.get("days") or []
    index = 1 if when == "tomorrow" else 0
    if len(days) <= index or not days[index].get("windows"):
        raise LiveError(f"Plan has no start times for {when}")
    today = days[index]
    best = today.get("best")
    if when == "tomorrow":
        day = today.get("date") or day
        weekday = today.get("label") or "tomorrow"
        spoken, on_card, run_date = f"tomorrow ({weekday})", weekday, day
    else:
        spoken, on_card, run_date = "today", "today", ""
    ask = "tomorrow" if when == "tomorrow" else "today"
    post_id = f"live-{city['key']}-{day}"
    tags = f"{city['tag']} #running"

    if best:
        sky = _sky(data, best["start"])
        start = _clock(best["start"])
        worst = max(today["windows"], key=lambda w: w.get("score", 0))
        contrast = ""
        if worst is not best and worst.get("status") in {"avoid", "caution"}:
            reason = _first_reason(worst)
            if reason:
                contrast = f"\n\nAt {_clock(worst['start'])} it's a different story: {reason[0].lower() + reason[1:]}."
        conditions = _conditions(best)
        sky_part = f", {sky}" if sky else ""
        lead = f"Running 5 miles in {city['name']} {spoken}? Best start: {start}. {conditions}{sky_part}."
        text = f"{lead}{contrast}\n\nWhen's your run {ask}?"
        short = f"{lead}\n\nWhen's your run {ask}?"  # used if the contrast line would pass 280
        card = {"layout": "stat", "eyebrow": f"Best time to run {on_card} · 5 miles", "stat": start,
                "headline": city["name"], "body": _card_line(best, sky), "conditions": _card_tiles(best, sky)}
    else:
        least_bad = min(today["windows"], key=lambda w: w.get("score", 0))
        reason = _first_reason(least_bad) or _first_reason(today["windows"][0])
        text = (f"Rough day to run in {city['name']}: every start time {spoken} is rated poor. "
                f"{reason}.\n\nTreadmill, rest day, or brave it?")
        short = text
        card = {"layout": "stat", "eyebrow": f"No good window {on_card} · 5 miles", "stat": "Rest day?",
                "headline": city["name"], "body": reason + ".",
                "conditions": _card_tiles(least_bad, _sky(data, least_bad["start"]) if least_bad.get("start") else "")}

    return {
        "id": post_id, "pillar": "live", "theme": "teal", **card,
        "x": text, "x_short": short, "caption": text, "tags": tags,
        "link_url": plan_link(city, post_id, run_date),
    }


def city_by_key(key: str) -> dict[str, Any]:
    """Return the city with this key (for example "nyc"), or raise LiveError."""
    for city in CITIES:
        if city["key"] == key.strip().lower():
            return city
    raise LiveError(f"Unknown city '{key}'. Choose from: {', '.join(c['key'] for c in CITIES)}")


def next_city(log: list[dict[str, Any]]) -> dict[str, Any]:
    """Rotate through CITIES based on how many live posts have gone out."""
    done = sum(1 for entry in log if str(entry.get("id", "")).startswith("live-"))
    return CITIES[done % len(CITIES)]
