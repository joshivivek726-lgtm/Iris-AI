import asyncio

import pytest

from backend.app import mcp_client, mcp_server, tools


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    monkeypatch.setattr(tools, "get_weather", lambda c: "WEATHER:" + c)


def test_mcp_is_off_by_default(monkeypatch):
    monkeypatch.delenv("USE_MCP", raising=False)
    def spy(*a, **k):
        raise AssertionError("MCP must not be called when USE_MCP is off")
    monkeypatch.setattr(mcp_client, "call_tool", spy)
    assert tools.run_tools("weather in Tampa") == "WEATHER:Tampa"


def test_mcp_used_when_enabled(monkeypatch):
    monkeypatch.setenv("USE_MCP", "true")
    seen = {}
    def fake(name, args, target=None):
        seen.update(name=name, args=args)
        return "VIA_MCP"
    monkeypatch.setattr(mcp_client, "call_tool", fake)
    assert tools.run_tools("weather in Tampa") == "VIA_MCP"
    assert seen == {"name": "get_weather", "args": {"city": "Tampa"}}


def test_falls_back_to_local_when_mcp_fails(monkeypatch):
    monkeypatch.setenv("USE_MCP", "true")
    def boom(*a, **k):
        raise RuntimeError("server down")
    monkeypatch.setattr(mcp_client, "call_tool", boom)
    assert tools.run_tools("weather in Tampa") == "WEATHER:Tampa"


def test_full_path_through_in_process_server(monkeypatch):
    monkeypatch.setenv("USE_MCP", "true")
    monkeypatch.setattr(
        mcp_client, "call_tool",
        lambda name, args, target=None: asyncio.run(
            mcp_client.call_tool_async(name, args, target=mcp_server.server)),
    )
    assert tools.run_tools("weather in Tampa") == "WEATHER:Tampa"
