import pytest
import requests

from backend.app import tools
from backend.app.tools import needs_search, run_tools, is_conversation_question

HISTORY = [
    {"role": "user", "content": "Whats the weather in Tampa?"},
    {"role": "assistant", "content": "Current weather in Tampa: partly cloudy."},
]


@pytest.mark.parametrize("msg", [
    "What did I just ask you?",
    "What did i just you?",
    "Once check the chat i had asked a question?",
    "What did I ask about the weather?",
    "Did we talk about Tampa earlier?",
])
def test_conversation_questions_skip_tools(msg):
    assert is_conversation_question(msg)
    assert needs_search(msg, HISTORY) is False


def test_recalls_previous_question_from_history():
    result = run_tools("What did I just ask you?", HISTORY)
    assert result is not None and "weather in Tampa" in result


def test_real_questions_still_search():
    assert needs_search("Who won the cricket match yesterday?", []) is True


class FakeResp:
    def raise_for_status(self):
        pass

    def json(self):
        return {"ok": True}


def test_get_json_retries_once(monkeypatch):
    calls = {"n": 0}

    def fake_get(url, params=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.ConnectionError("boom")
        return FakeResp()

    monkeypatch.setattr(tools.requests, "get", fake_get)
    assert tools._get_json("http://example.test", {}) == {"ok": True}
    assert calls["n"] == 2
