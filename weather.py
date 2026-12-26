"""Local weather for the display, from Open-Meteo (free, no key, no account).

Turned on by setting weather_latitude and weather_longitude in config.json.
Only those rounded coordinates are sent; nothing about the person or what
they asked. The result is kept for 30 minutes, so asking about the weather
all day costs one lookup every half hour at most.
"""
import json
import time
import urllib.parse
import urllib.request

CACHE_SECONDS = 30 * 60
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


def weather_text(cfg):
    """A short local forecast, or "" if weather isn't set up or can't be reached."""
    lat, lon = cfg.get("weather_latitude"), cfg.get("weather_longitude")
    if lat in (None, "") or lon in (None, ""):
        return ""
    key = (round(float(lat), 2), round(float(lon), 2))
    if _cache["key"] == key and time.time() - _cache["at"] < CACHE_SECONDS:
        return _cache["text"]
    q = urllib.parse.urlencode({
        "latitude": key[0], "longitude": key[1],
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
        "timezone": cfg.get("timezone", "America/New_York"), "forecast_days": 3,
    })
    try:
        with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + q, timeout=8) as r:
            text = describe(json.loads(r.read().decode("utf-8")))
    except Exception as e:
        print("Weather lookup failed:", e)
        # Keep a recent forecast rather than nothing, for up to 3 hours.
        return _cache["text"] if _cache["key"] == key and time.time() - _cache["at"] < 3 * 3600 else ""
    _cache.update(at=time.time(), key=key, text=text)
    return text
