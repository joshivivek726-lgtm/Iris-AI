import pytest
from backend.app import tools


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    tools._wiki_cache.clear()
    monkeypatch.setattr(tools, "web_search", lambda q, *a, **k: "SEARCH")
    monkeypatch.setattr(tools, "get_weather", lambda c: "WEATHER:" + c)


@pytest.mark.parametrize("msg,topic", [
    ("who is Ada Lovelace", "Ada Lovelace"),
    ("what is photosynthesis?", "photosynthesis"),
    ("tell me about the Eiffel Tower", "Eiffel Tower"),
])
def test_topics_detected(msg, topic):
    assert tools.wiki_topic(msg) == topic


@pytest.mark.parametrize("msg", [
    "who is the president of France", "what is it", "what is your name",
    "what time does the store open", "what is the weather", "what is 2 + 2",
    "what is the latest news",
])
def test_not_lookup(msg):
    assert tools.wiki_topic(msg) is None


def _fake(search_hits, summary):
    def fake(url, params, attempts=2, headers=None):
        if "w/api.php" in url:
            return {"query": {"search": search_hits}}
        return summary
    return fake


def test_lookup_found(monkeypatch):
    monkeypatch.setattr(tools, "_get_json", _fake([{"title": "Ada Lovelace"}],
        {"title": "Ada Lovelace", "extract": "Ada was a mathematician. She wrote notes. Third. Fourth."}))
    out = tools.run_tools("who is Ada Lovelace")
    assert "Ada was a mathematician" in out and "Fourth" not in out


def test_lookup_no_result(monkeypatch):
    monkeypatch.setattr(tools, "_get_json", _fake([], {}))
    assert "No Wikipedia article" in tools.run_tools("who is Zzqxv Plorp")


def test_disambiguation_is_no_result(monkeypatch):
    monkeypatch.setattr(tools, "_get_json", _fake([{"title": "Mercury"}],
        {"type": "disambiguation", "extract": "Mercury may refer to"}))
    assert "No Wikipedia article" in tools.run_tools("what is mercury")


def test_lookup_error_falls_through(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(tools, "_get_json", boom)
    assert tools.run_tools("who is Ada Lovelace") == "SEARCH"


@pytest.mark.parametrize("msg,city", [
    ("what's the forecast for Tampa", "Tampa"),
    ("weather in Tampa tomorrow", "Tampa"),
    ("will it rain tomorrow", tools.DEFAULT_CITY),
])
def test_forecast_routes(monkeypatch, msg, city):
    monkeypatch.setattr(tools, "get_forecast", lambda c: "FORECAST:" + c)
    assert tools.run_tools(msg) == "FORECAST:" + city


def test_current_weather_still_current(monkeypatch):
    monkeypatch.setattr(tools, "get_forecast", lambda c: "FORECAST")
    assert tools.run_tools("weather in Tampa") == "WEATHER:Tampa"


def test_forecast_format(monkeypatch):
    def fake(url, params, attempts=2, headers=None):
        if "geocoding" in url:
            return {"results": [{"name": "Tampa", "latitude": 1, "longitude": 2}]}
        return {"daily": {"time": ["2026-12-10", "2026-12-11", "2026-12-12"],
                          "weather_code": [0, 61, 3],
                          "temperature_2m_max": [75, 70, 68], "temperature_2m_min": [60, 55, 52],
                          "precipitation_probability_max": [5, None, 40]}}
    monkeypatch.setattr(tools, "_get_json", fake)
    out = tools.get_forecast("Tampa")
    assert "Tomorrow" in out and "Saturday" in out and "40%" in out
