"""Simple tools that give Iris real-world information"""

import difflib
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional

import requests

logger = logging.getLogger(__name__)

_search_cache = {}  # query -> (timestamp, result)
CACHE_SECONDS = 300

DEFAULT_CITY = "Wesley Chapel"

WEB_SEARCH_INTENT = re.compile(
    r"\b(?:"
    r"search(?:\s+for)?|look\s+up|google|find\s+online|"
    r"latest|newest|recent|recently|current|currently|now|future|update|updates|"
    r"what(?:'s| is) new|what happened|what(?:'s| has) happened|happening|"
    r"today|yesterday|tomorrow|this\s+(?:week|month|year)|"
    r"as\s+of|so\s+far|to\s+date|upcoming|scheduled|announced|"
    r"status\s+of|results\s+for|who\s+won|who\s+is\s+leading|"
    r"historical|history\s+of|previous|in\s+the\s+past|expected|"
    r"polls?|polling|elections?|midterms?|scores?|standings|since|"
    r"(?:19|20)\d{2}"
    r")\b",
    re.IGNORECASE,
)


FOLLOW_UP = re.compile(
    r"\b(?:then|regarding|i\s+asked|i\s+meant|as\s+i\s+said|that\s+match|that\s+game|same\s+match|scores?|results?|outcome|winner|i\s+want)\b",
    re.IGNORECASE,
)


def get_current_time() -> str:
    now = datetime.now()
    return now.strftime("The current date is %A, %B %d, %Y, and the time is %I:%M %p.")



_TIME_Q = re.compile(
    r"(?i)\bwhat(?:'s|s|\s+is)?(?:\s+the)?\s+(?:current\s+|local\s+)?time"
    r"(?=\s+(?:is\s+it|now|right|in|at|for|today|here|there)\b|\s*[?.!,]*\s*$)"
    r"|\b(?:current|local)\s+time\b"
    r"|\btime\s+(?:is\s+)?(?:it\s+)?in\s+[A-Za-z]"
    r"|\btime\s+is\s+it\b"
)


def is_time_question(message: str) -> bool:
    """True for 'what time is it', 'what is the time in India', 'time in London' and similar."""
    return bool(_TIME_Q.search(message))


def _time_reply(message: str) -> str:
    logger.info("Tool used: time")
    place = extract_time_place(message)
    if place:
        try:
            return _call("get_time", {"place": place}, lambda: get_time_in_place(place))
        except Exception as e:
            logger.error("Time lookup failed: %s", e)
            return "I couldn't look up the time for that place right now."
    return _call("get_time", {}, lambda: get_current_time())


_TIME_FILLER = re.compile(r"(?i)\b(right now|at the moment|currently|today|now)\b")
_TIME_PLACE = re.compile(r"(?i)\b(?:in|at|for)\s+([A-Za-z][A-Za-z .'\-]{1,60}?)\s*[?.!,]*\s*$")
_NOT_A_PLACE = {"home", "here", "my place", "my city", "my location", "the morning", "the evening"}


def extract_time_place(message: str):
    """Return the place a time question is about, or None for 'what time is it?'."""
    text = _TIME_FILLER.sub("", message).strip()
    match = _TIME_PLACE.search(text)
    if not match:
        return None
    place = " ".join(match.group(1).split())
    return None if place.lower() in _NOT_A_PLACE else place


def _local_time(offset_seconds, now_utc=None):
    from datetime import datetime as _dt, timedelta, timezone

    now_utc = now_utc or _dt.now(timezone.utc)
    return now_utc + timedelta(seconds=offset_seconds)


def get_time_in_place(place: str) -> str:
    """Local time for a named place, using Open-Meteo for the time zone (no API key)."""
    geo = _get_json(
        "https://geocoding-api.open-meteo.com/v1/search",
        {"name": place, "count": 1},
    )
    if not geo.get("results"):
        return f"I couldn't find a place called {place}."
    found = geo["results"][0]
    data = _get_json(
        "https://api.open-meteo.com/v1/forecast",
        {
            "latitude": found["latitude"],
            "longitude": found["longitude"],
            "current": "temperature_2m",
            "timezone": "auto",
        },
    )
    offset = data.get("utc_offset_seconds")
    if offset is None:
        raise ValueError("no time zone offset in response")
    local = _local_time(offset)
    name = found.get("name", place)
    country = found.get("country")
    label = f"{name}, {country}" if country and country != name else name
    reply = f"The current time in {label} is {local:%I:%M %p} on {local:%A, %B %d, %Y}."
    if str(found.get("feature_code", "")).startswith("PCL"):
        reply += f" This is the time in {data.get('timezone', 'its main zone')}; countries with several time zones can differ."
    return reply


WEATHER_CODES = {
    0: "clear sky",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "foggy",
    48: "foggy",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "rain showers",
    81: "rain showers",
    82: "heavy rain showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with hail",
}


def _get_json(url: str, params: dict, attempts: int = 2, headers: Optional[dict] = None) -> dict:
    """GET JSON with one automatic retry (the first call after idle is often slow)."""
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            extra = {"headers": headers} if headers else {}
            resp = requests.get(url, params=params, timeout=10, **extra)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            last_error = e
            logger.warning("GET %s failed (attempt %d/%d): %s", url, attempt, attempts, e)
    raise last_error


def get_weather(city: str) -> str:
    """Current weather for a city using Open-Meteo (no API key needed)."""
    geo = _get_json(
        "https://geocoding-api.open-meteo.com/v1/search",
        {"name": city, "count": 1},
    )
    if not geo.get("results"):
        return f"I couldn't find a place called {city}."
    place = geo["results"][0]
    weather = _get_json(
        "https://api.open-meteo.com/v1/forecast",
        {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,wind_speed_10m,weather_code",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
        },
    )["current"]
    sky = WEATHER_CODES.get(weather["weather_code"], "unknown conditions")
    return (
        f"Current weather in {place['name']}: {sky}, "
        f"{weather['temperature_2m']}°F, wind {weather['wind_speed_10m']} mph."
    )


def web_search(query: str) -> str:
    """Latest headlines via Google News RSS (no API key, not rate limited)."""
    topic = re.sub(
        r"(?i)\b(search for|look up|google|what are|what is|who are|who is|tell me about|show me|find|the latest|latest news|current news|news about|i want|total|whats|what's|then|regarding|i asked|i meant|as i said|for yesterday|held on|the result of)\b",
        "",
        query,
    )
    search_query = re.sub(r"\s+", " ", topic or query).strip(" ?.!")
    search_query = re.sub(r"(?i)\bindian\s+vs\b", "India vs", search_query)
    search_query = re.sub(r"(?i)\bman\s*city\b|\bmancity\b", "Manchester City", search_query)
    search_query = re.sub(r"(?i)\bman\s*(?:u|utd|united)\b", "Manchester United", search_query)
    search_query = re.sub(r"(?i)\bwest\s*indies\b", "West Indies", search_query)
    lowered = search_query.lower()
    if "score" in lowered and any(t in lowered for t in ("cricket", "west indies", "t20", "20-20", "20 20")):
        search_query = re.sub(r"(?i)\b20[- ]20\b", "T20", search_query)
        if "cricket" not in lowered:
            search_query += " cricket"

    cached = _search_cache.get(search_query)
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return cached[1]

    items = []
    errors = 0
    # Try the last 7 days first, then fall back to any date
    for q in (search_query + " when:7d", search_query):
        try:
            resp = requests.get(
                "https://news.google.com/rss/search",
                params={"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"},
                timeout=10,
            )
            resp.raise_for_status()
            items = ET.fromstring(resp.content).findall("./channel/item")[:6]
        except Exception as e:
            errors += 1
            logger.error("News search failed: %s", e)
            continue
        if items:
            break

    if not items:
        if errors == 2:
            return "Web search failed. Please try again shortly."
        return f"I could not find any recent news about: {search_query}."

    output = "Web search results:\n" + "\n".join(
        f"- {i.findtext('title')} ({i.findtext('pubDate')})" for i in items
    )
    _search_cache[search_query] = (time.time(), output)
    return output


CONVERSATION_Q = re.compile(
    r"\b(?:what\s+(?:did|have)\s+(?:i|we)\b"
    r"|did\s+(?:i|we)\s+(?:ask|say|tell|talk|discuss|mention)"
    r"|(?:my|the)\s+(?:last|previous|first|earlier)\s+(?:question|message|prompt)"
    r"|(?:check|read|look\s+at|scroll)\s+(?:the\s+)?(?:chat|conversation|history)"
    r"|(?:chat|conversation)\s+history"
    r"|(?:earlier|before)\s+in\s+(?:this|our)\s+(?:chat|conversation)"
    r"|repeat\s+(?:that|what\s+you\s+said))",
    re.IGNORECASE,
)
LAST_QUESTION_Q = re.compile(
    r"\bwhat\s+did\s+i\s+(?:just\s+)?(?:ask|say)\b|\bmy\s+(?:last|previous)\s+(?:question|message)\b",
    re.IGNORECASE,
)


def is_conversation_question(message: str) -> bool:
    """True when the user is asking about the chat itself, not the outside world."""
    return bool(CONVERSATION_Q.search(message))


def recall_previous_question(message: str, history: Optional[list]) -> Optional[str]:
    """Answer 'what did I just ask?' straight from saved history."""
    if not history or not LAST_QUESTION_Q.search(message):
        return None
    for m in reversed(history):
        if m.get("role") == "user":
            text = m.get("content", "").strip()
            if text and not is_conversation_question(text):
                return f'You just asked: "{text}"'
    return None


QUESTION_START = re.compile(
    r"^\s*(?:is|are|was|were|did|does|do|has|have|had|will|can|could|who|whom|whose|what|whats|what's|when|where|which|why|how)\b",
    re.IGNORECASE,
)
NO_SEARCH = re.compile(
    r"\b(?:my\s+name|remember|who\s+am\s+i|your\s+name|who\s+are\s+you|thank|thanks|joke|poem|story|write\s+me|translate)\b",
    re.IGNORECASE,
)
MATH = re.compile(r"\d\s*(?:[-+*/x]|plus|minus|times|divided\s+by)\s*\d", re.IGNORECASE)


def needs_search(message: str, history: Optional[list] = None) -> bool:
    """Search for explicit requests, follow-ups, and any factual question."""
    if is_conversation_question(message):
        return False
    if WEB_SEARCH_INTENT.search(message) or _is_short_follow_up(message, history):
        return True
    if NO_SEARCH.search(message) or MATH.search(message):
        return False
    if len(re.findall(r"[A-Za-z0-9]+", message)) < 3:
        return False
    return bool(QUESTION_START.search(message)) or message.strip().endswith("?")


_DATE_Q = re.compile(
    r"(?i)\b(?:what day|today'?s date|what date|what(?:'s| is) the date)\b"
)
_WEATHER_Q = re.compile(
    r"(?i)\bweather\b"
    r"|\bhow (?:hot|cold|warm) is it\b"
    r"|\bis it (?:raining|snowing|hot|cold|warm)\b"
    r"|\btemperature\s+(?:outside|today|now|right now|here|in\b)"
    r"|\b(?:current|today'?s|outside) temperature\b"
)

# Words that look like "weather" but are not (similarity to "weather" is ~0.86).
_WEATHER_TYPO_SKIP = {"weather", "whether", "wither"}


def _fix_weather_typos(message: str) -> str:
    """Rewrite near-misses of 'weather' so a typo still reaches the weather tool
    instead of the model, which would invent an answer."""
    msg = re.sub(r"(?i)\bweathe\s+rin\b", "weather in", message)  # 'weathe rin tampa'

    def fix(m):
        word = m.group(0)
        lw = word.lower()
        if lw in _WEATHER_TYPO_SKIP or not lw.startswith("w") or not 5 <= len(lw) <= 9:
            return word
        if difflib.SequenceMatcher(None, lw, "weather").ratio() >= 0.8:
            return "weather"
        return word

    return re.sub(r"[A-Za-z]+", fix, msg)



def _mcp_enabled() -> bool:
    import os
    return os.getenv("USE_MCP", "").strip().lower() in ("1", "true", "yes")


def _call(name: str, arguments: dict, local):
    """Run a tool through MCP when USE_MCP is on; fall back to the local function on any failure."""
    if _mcp_enabled():
        try:
            from backend.app import mcp_client
            return mcp_client.call_tool(name, arguments)
        except Exception as e:
            logger.warning("MCP call %s failed, using local tool: %s", name, e)
    return local()


def run_tools(message: str, history: Optional[list] = None) -> Optional[str]:
    """Return tool output if the message needs it, otherwise None."""
    if is_conversation_question(message):
        return recall_previous_question(message, history)
    text = message.lower()
    if is_time_question(message):
        return _time_reply(message)
    if _DATE_Q.search(message):
        logger.info("Tool used: time")
        place = extract_time_place(message)
        if place:
            try:
                return _call("get_time", {"place": place}, lambda: get_time_in_place(place))
            except Exception as e:
                logger.error("Time lookup failed: %s", e)
                return "I couldn't look up the time for that place right now."
        return _call("get_time", {}, lambda: get_current_time())
    if _FORECAST_Q.search(message):
        city = _city_from(message)
        logger.info("Tool used: forecast (%s)", city)
        try:
            return _call("get_forecast", {"city": city}, lambda: get_forecast(city))
        except Exception as e:
            logger.error("Forecast tool failed: %s", e)
            return "The forecast service is unavailable right now."
    fixed = _fix_weather_typos(message)
    if _WEATHER_Q.search(fixed):
        match = re.search(r"\bin ([a-zA-Z ]+?)(?:[?.!,]|$)", fixed)
        city = _TIME_FILLER.sub("", match.group(1)).strip() if match else ""
        city = city or DEFAULT_CITY
        logger.info(f"Tool used: weather ({city})")
        try:
            return _call("get_weather", {"city": city}, lambda: get_weather(city))
        except Exception as e:
            logger.error(f"Weather tool failed: {e}")
            return "The weather service is unavailable right now."
    topic = wiki_topic(message)
    if topic:
        logger.info("Tool used: wikipedia lookup (%s)", topic)
        try:
            return _call("lookup_wikipedia", {"topic": topic}, lambda: lookup_wikipedia(topic))
        except Exception as e:
            logger.error("Wikipedia lookup failed: %s", e)
    if needs_search(message, history):
        logger.info("Tool used: web search")
        try:
            return _call("search_news", {"query": _with_context(message, history)}, lambda: web_search(_with_context(message, history)))
        except Exception as e:
            logger.error("Web search failed: %s", e)
            return "Web search failed. Please try again shortly."
    return None


def _is_short_follow_up(message: str, history: Optional[list]) -> bool:
    return (
        bool(history) and len(message.split()) <= 10 and bool(FOLLOW_UP.search(message))
    )


def _with_context(message: str, history: Optional[list]) -> str:
    """For short follow-ups, prepend the user's last substantial question."""
    if not _is_short_follow_up(message, history):
        return message
    for m in reversed(history):
        if m.get("role") == "user" and len(m.get("content", "").split()) >= 6:
            return f"{m['content']} {message}"
    return message


# ---- Wikipedia lookup and weather forecast ----
from urllib.parse import quote as _quote

WIKI_CACHE_SECONDS = 3600
_wiki_cache = {}
WIKI_HEADERS = {"User-Agent": "IrisAI/1.2 (https://github.com/joshivivek726-lgtm/Iris-AI)"}

_WIKI_Q = re.compile(
    r"(?i)^\s*(?:who\s+(?:is|was|were|are)|what\s+(?:is|are|was|were)"
    r"|tell\s+me\s+about|define|explain|when\s+(?:was|were))\s+"
    r"(?:the\s+|a\s+|an\s+)?(.+?)\s*[?.!]*\s*$"
)
_WIKI_SKIP = re.compile(
    r"(?i)\b(news|latest|current|currently|today|tonight|now|score|scores|price|stock|"
    r"weather|forecast|president|prime minister|ceo|champion|winner|results?|time|date)\b"
)
_PRONOUN_START = re.compile(r"(?i)^(?:it|he|she|they|this|that|these|those|you|your|i|me|my|we|us|there|here)\b")


def wiki_topic(message: str):
    """Topic of an encyclopedic question ('who is Ada Lovelace'), or None."""
    if NO_SEARCH.search(message) or MATH.search(message) or _WIKI_SKIP.search(message):
        return None
    m = _WIKI_Q.match(message)
    if not m or _PRONOUN_START.match(m.group(1)):
        return None
    words = re.findall(r"[A-Za-z0-9'\-]+", m.group(1))
    return " ".join(words) if 1 <= len(words) <= 6 else None


def _wiki_none(topic: str) -> str:
    return (
        f"No Wikipedia article was found for: {topic}. "
        "Tell the user you could not find it. Do not guess or answer from memory."
    )


def lookup_wikipedia(topic: str) -> str:
    """Short Wikipedia summary for a topic (no API key). Output is outside text: fence it."""
    key = topic.lower()
    cached = _wiki_cache.get(key)
    if cached and time.time() - cached[0] < WIKI_CACHE_SECONDS:
        return cached[1]
    found = _get_json(
        "https://en.wikipedia.org/w/api.php",
        {"action": "query", "list": "search", "srsearch": topic, "srlimit": 1, "format": "json"},
        headers=WIKI_HEADERS,
    )
    hits = found.get("query", {}).get("search", [])
    if not hits:
        return _wiki_none(topic)
    title = hits[0]["title"]
    page = _get_json(
        "https://en.wikipedia.org/api/rest_v1/page/summary/" + _quote(title.replace(" ", "_"), safe=""),
        {},
        headers=WIKI_HEADERS,
    )
    extract = (page.get("extract") or "").strip()
    if page.get("type") == "disambiguation" or not extract:
        return _wiki_none(topic)
    extract = " ".join(re.split(r"(?<=[.!?])\s+", extract)[:3])[:700]
    output = f"Wikipedia summary ({page.get('title', title)}):\n{extract}"
    _wiki_cache[key] = (time.time(), output)
    return output


_FORECAST_Q = re.compile(
    r"(?i)\bforecast\b"
    r"|\bwill it (?:rain|snow|be (?:hot|cold|warm|sunny|cloudy))\b"
    r"|\b(?:weather|rain|snow)\b.{0,40}\b(?:tomorrow|this weekend|this week|next week)\b"
    r"|\b(?:tomorrow|this weekend)\b.{0,40}\b(?:weather|rain|snow)\b"
)
_CITY_FILLER = re.compile(r"(?i)\b(tomorrow|tonight|today|now|right now|this week|this weekend|next week)\b")


def _city_from(message: str) -> str:
    match = re.search(r"\b(?:in|for) ([a-zA-Z ]+?)(?:[?.!,]|$)", message)
    city = _CITY_FILLER.sub("", match.group(1)).strip() if match else ""
    return city or DEFAULT_CITY


def get_forecast(city: str) -> str:
    """Three-day forecast from Open-Meteo (no API key)."""
    from datetime import datetime as _dt

    geo = _get_json("https://geocoding-api.open-meteo.com/v1/search", {"name": city, "count": 1})
    if not geo.get("results"):
        return f"I couldn't find a place called {city}."
    place = geo["results"][0]
    d = _get_json(
        "https://api.open-meteo.com/v1/forecast",
        {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "temperature_unit": "fahrenheit",
            "forecast_days": 3,
            "timezone": "auto",
        },
    )["daily"]
    lines = []
    for i, day in enumerate(d["time"]):
        label = ("Today", "Tomorrow")[i] if i < 2 else _dt.strptime(day, "%Y-%m-%d").strftime("%A")
        sky = WEATHER_CODES.get(d["weather_code"][i], "unknown conditions")
        rain = d["precipitation_probability_max"][i]
        rain_txt = f", {rain}% chance of precipitation" if rain is not None else ""
        lines.append(f"- {label}: {sky}, high {round(d['temperature_2m_max'][i])}°F, low {round(d['temperature_2m_min'][i])}°F{rain_txt}")
    return f"Forecast for {place['name']}:\n" + "\n".join(lines)
