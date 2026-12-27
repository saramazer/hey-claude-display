"""Local weather for the display, from Open-Meteo (free, no key, no account).

Turned on by setting weather_latitude and weather_longitude in config.json.
Only those rounded coordinates are sent; nothing about the person or what
they asked. A background thread looks it up every 30 minutes (10 after a failure),
so a question never waits for the weather service.
"""
import json
import time
import urllib.parse
import urllib.request

REFRESH_SECONDS = 30 * 60
RETRY_SECONDS = 10 * 60
KEEP_SECONDS = 3 * 3600       # an older forecast than this is wrong more often than useful
_cache = {"at": 0.0, "key": None, "text": ""}

# Open-Meteo weather codes in plain words.
CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy",
    45: "foggy", 48: "foggy with frost",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "rain showers", 81: "rain showers", 82: "heavy rain showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail",
}


def _words(code):
    return CODES.get(int(code or 0), "mixed weather")


def describe(data):
    """Turns an Open-Meteo forecast into a few plain sentences for Claude."""
    cur = data.get("current", {})
    daily = data.get("daily", {})
    parts = []
    if cur:
        parts.append(f"Right now it is {round(cur.get('temperature_2m', 0))}°F and {_words(cur.get('weather_code'))}"
                     f", with wind about {round(cur.get('wind_speed_10m', 0))} mph.")
    labels = ["Today", "Tomorrow", "The day after"]
    for i, day in enumerate(daily.get("time", [])[:3]):
        try:
            hi = round(daily["temperature_2m_max"][i])
            lo = round(daily["temperature_2m_min"][i])
            rain = daily.get("precipitation_probability_max", [None] * 3)[i]
            sky = _words(daily["weather_code"][i])
        except (KeyError, IndexError, TypeError):
            continue
        chance = f", {rain}% chance of rain or snow" if rain is not None else ""
        parts.append(f"{labels[i]}: {sky}, high {hi}°F, low {lo}°F{chance}.")
    return " ".join(parts)


def _place(cfg):
    lat, lon = cfg.get("weather_latitude"), cfg.get("weather_longitude")
    if lat in (None, "") or lon in (None, ""):
        return None
    return round(float(lat), 2), round(float(lon), 2)


def weather_text(cfg):
    """The last forecast, or "" if weather isn't set up or hasn't been reached for 3 hours.
    Only reads what refresh() saved, so it never waits."""
    key = _place(cfg)
    if key is None or _cache["key"] != key or time.time() - _cache["at"] > KEEP_SECONDS:
        return ""
    return _cache["text"]


def refresh(cfg):
    """Looks the forecast up. Returns False if that failed; the last forecast is then kept."""
    key = _place(cfg)
    if key is None:
        return True
    q = urllib.parse.urlencode({
        "latitude": key[0], "longitude": key[1],
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
        "timezone": cfg.get("timezone", "America/New_York"), "forecast_days": 3,
    })
    try:
        with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + q, timeout=20) as r:
            text = describe(json.loads(r.read().decode("utf-8")))
    except Exception as e:
        print("Weather lookup failed, trying again in 10 minutes:", e)
        return False
    _cache.update(at=time.time(), key=key, text=text)
    return True


def loop(cfg):
    """Runs in its own thread, started by server.py."""
    while True:
        time.sleep(REFRESH_SECONDS if refresh(cfg) else RETRY_SECONDS)
