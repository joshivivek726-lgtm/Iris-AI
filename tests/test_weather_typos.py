import pytest

from backend.app import routes, tools
from backend.app.tools import _WEATHER_Q, _fix_weather_typos


@pytest.fixture
def spy(monkeypatch, authed_client):
    cities = []
    monkeypatch.setattr(tools, "get_weather", lambda city: cities.append(city) or f"WEATHER[{city}]")
    model_calls = []

    def fake_ollama(messages, model=None):
        model_calls.append(messages)
        return "LLM-WAS-CALLED"

    # Stub only the model call. generate_response stays real, so run_tools runs.
    monkeypatch.setattr(routes.LLMService, "call_ollama", staticmethod(fake_ollama))
    return authed_client, cities, model_calls


@pytest.mark.parametrize(
    "msg,city",
    [
        ("whats the weathe rin tampa", "tampa"),  # exact message from the bug report
        ("whats the wether in denver", "denver"),
        ("wheather in seattle", "seattle"),
        ("what is the weater in boston", "boston"),
    ],
)
def test_typos_reach_weather_tool_not_the_model(spy, msg, city):
    client, cities, model_calls = spy
    r = client.post("/api/chat", json={"message": msg})
    assert r.status_code == 200
    assert r.json()["response"] == f"WEATHER[{city}]"
    assert cities[-1].lower() == city
    assert model_calls == []  # the model was never asked to guess


@pytest.mark.parametrize(
    "msg",
    [
        "I wonder whether it works",
        "tell me whether to go",
        "what temperature should I bake chicken at",
        "my leather jacket is nice",
        "hello there",
    ],
)
def test_non_weather_text_is_not_rewritten_into_weather(msg):
    assert not _WEATHER_Q.search(_fix_weather_typos(msg))


def test_correct_spelling_unchanged():
    assert _fix_weather_typos("what is the weather in Tampa") == "what is the weather in Tampa"


@pytest.mark.parametrize("msg", ["I wonder whether it works", "tell me whether to go"])
def test_non_weather_text_still_goes_to_the_model(spy, msg):
    client, cities, model_calls = spy
    r = client.post("/api/chat", json={"message": msg})
    assert r.status_code == 200
    assert r.json()["response"] == "LLM-WAS-CALLED"
    assert cities == []
    assert len(model_calls) == 1
