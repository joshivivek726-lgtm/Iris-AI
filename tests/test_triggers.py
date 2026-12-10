import pytest
from backend.app import tools


@pytest.fixture(autouse=True)
def fake_tools(monkeypatch):
    monkeypatch.setattr(tools, "get_current_time", lambda: "TIME")
    monkeypatch.setattr(tools, "get_weather", lambda city: "WEATHER:" + city)
    monkeypatch.setattr(tools, "web_search", lambda q: "SEARCH")


def test_store_hours_is_not_a_time_question():
    assert tools.run_tools("what time does the store open") != "TIME"


def test_what_time_is_it_still_works():
    assert tools.run_tools("what time is it") == "TIME"


@pytest.mark.parametrize("msg", ["what day is it", "what's the date today", "what is the date"])
def test_date_questions_use_time_tool(msg):
    assert tools.run_tools(msg) == "TIME"


@pytest.mark.parametrize("msg,city", [
    ("weather in Tampa", "Tampa"),
    ("what's the weather like in Tampa today?", "Tampa"),
    ("how cold is it in Paris", "Paris"),
])
def test_weather_city(msg, city):
    assert tools.run_tools(msg) == "WEATHER:" + city


@pytest.mark.parametrize("msg", ["is it raining", "how hot is it", "what's the temperature outside"])
def test_weather_phrasings_use_default_city(msg):
    assert str(tools.run_tools(msg)).startswith("WEATHER:")


def test_cooking_temperature_is_not_weather():
    assert not str(tools.run_tools("what temperature should I bake chicken at")).startswith("WEATHER:")
