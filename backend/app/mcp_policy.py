"""Single source of truth for which tools Iris exposes over MCP."""

ALLOWED_TOOLS = frozenset(
    {"get_time", "get_weather", "get_forecast", "search_news", "lookup_wikipedia"}
)
