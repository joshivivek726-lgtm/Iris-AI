import pytest

from backend.app import tools


@pytest.mark.parametrize("message", [
    "what time is it",
    "What time is it in Tokyo?",
    "what is the time in india",
    "what is time in london",
    "what's the time",
    "whats the time in paris",
    "current time in Berlin",
    "time in Sydney",
    "what time is it right now",
])
def test_time_questions_are_detected(message):
    assert tools.is_time_question(message)


@pytest.mark.parametrize("message", [
    "what is the time complexity of quicksort",
    "what time zone is Chicago in",
    "what is the best time to visit Japan",
    "who won the match",
])
def test_other_questions_are_not_time_questions(message):
    assert not tools.is_time_question(message)


def test_run_tools_routes_india_and_london_to_the_time_tool(monkeypatch):
    monkeypatch.setattr(tools, "get_time_in_place", lambda place: f"TIME IN {place}")
    assert tools.run_tools("what is the time in india") == "TIME IN india"
    assert tools.run_tools("what is time in london") == "TIME IN london"


@pytest.mark.parametrize("message, place", [
    ("ehat time is in canada", "canada"),
    ("what time is in tokyo", "tokyo"),
    ("time is it in Paris", "Paris"),
])
def test_loose_wording_still_reaches_the_time_tool(message, place):
    assert tools.is_time_question(message)
    assert tools.extract_time_place(message) == place
