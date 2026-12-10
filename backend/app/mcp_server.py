"""Iris tools exposed as an MCP server (stdio).

Run with: python -m backend.app.mcp_server
Nothing in this process may print to stdout: stdout carries the MCP protocol.
Tools return raw text. Fencing with wrap_untrusted stays in routes.py.
"""
import re

from mcp.server.mcpserver import MCPServer

from backend.app import tools

_SAFE_ARG = re.compile(r"^[^\x00-\x1f\x7f<>{}\\]+$")

server = MCPServer("iris-tools", instructions="Time, weather, forecast, news and Wikipedia tools for Iris.")


def _clean(value: str, field: str, max_len: int = 80) -> str:
    value = " ".join((value or "").split())
    if not value:
        raise ValueError(f"{field} is required")
    if len(value) > max_len or not _SAFE_ARG.match(value):
        raise ValueError(f"Invalid {field}")
    return value


@server.tool()
def get_time(place: str = "") -> str:
    """Current time, or the local time in a named place."""
    if not place.strip():
        return tools.get_current_time()
    return tools.get_time_in_place(_clean(place, "place"))


@server.tool()
def get_weather(city: str) -> str:
    """Current weather for a city."""
    return tools.get_weather(_clean(city, "city"))


@server.tool()
def get_forecast(city: str) -> str:
    """Three-day forecast for a city."""
    return tools.get_forecast(_clean(city, "city"))


@server.tool()
def search_news(query: str) -> str:
    """Recent news headlines for a topic."""
    return tools.web_search(_clean(query, "query", max_len=200))


@server.tool()
def lookup_wikipedia(topic: str) -> str:
    """Short Wikipedia summary for a topic."""
    return tools.lookup_wikipedia(_clean(topic, "topic"))


if __name__ == "__main__":
    server.run(transport="stdio")
