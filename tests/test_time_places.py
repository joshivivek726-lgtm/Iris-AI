from datetime import datetime, timezone

import pytest

from backend.app import tools


@pytest.mark.parametrize("message, place", [
    ("What time is it in Canada?", "Canada"),
    ("what's the time in New York right now", "New York"),
    ("current time in Tokyo", "Tokyo"),
    ("What time is it in Tampa?", "Tampa"),
    ("What time is it?", None),
    ("what day is it today", None),
    ("what time is it at home", None),
])
def test_extract_time_place(message, place):
    assert tools.extract_time_place(message) == place


def test_local_time_applies_offset():
    now = datetime(2026, 12, 3, 2, 15, tzinfo=timezone.utc)
    local = tools._local_time(-18000, now_utc=now)
    assert (local.day, local.hour, local.minute) == (2, 21, 15)


def fake_api(results, offset=-18000, tz="America/Toronto"):
    def _get(url, params, attempts=2):
        if "geocoding" in url:
            return {"results": results} if results else {}
        return {"utc_offset_seconds": offset, "timezone": tz}
    return _get


def test_time_in_place_names_the_place(monkeypatch):
    monkeypatch.setattr(tools, "_get_json", fake_api(
        [{"name": "Toronto", "country": "Canada", "latitude": 43.7, "longitude": -79.4, "feature_code": "PPLA"}]))
    reply = tools.get_time_in_place("Toronto")
    assert reply.startswith("The current time in Toronto, Canada is ")
    assert "spans several" not in reply


def test_country_names_warn_about_multiple_zones(monkeypatch):
    monkeypatch.setattr(tools, "_get_json", fake_api(
        [{"name": "Canada", "country": "Canada", "latitude": 60, "longitude": -95, "feature_code": "PCLI"}]))
    reply = tools.get_time_in_place("Canada")
    assert "can differ" in reply and "America/Toronto" in reply


def test_unknown_place(monkeypatch):
    monkeypatch.setattr(tools, "_get_json", fake_api([]))
    assert tools.get_time_in_place("Zzzzland") == "I couldn't find a place called Zzzzland."


def test_run_tools_uses_place_and_falls_back(monkeypatch):
    monkeypatch.setattr(tools, "get_time_in_place", lambda place: f"TIME IN {place}")
    assert tools.run_tools("What time is it in Canada?") == "TIME IN Canada"
    assert "The current date is" in tools.run_tools("What time is it?")

    def boom(place):
        raise RuntimeError("network down")

    monkeypatch.setattr(tools, "get_time_in_place", boom)
    assert "couldn't look up the time" in tools.run_tools("What time is it in Canada?")
