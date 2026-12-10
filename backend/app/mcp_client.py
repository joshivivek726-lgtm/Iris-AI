"""MCP client for Iris: calls the tool server over stdio.

Only tools in ALLOWED_TOOLS can be called, whatever the caller asks for.
Safe to call from sync code, with or without a running event loop.
"""
import asyncio
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mcp import Client, StdioServerParameters

from backend.app.mcp_policy import ALLOWED_TOOLS

TIMEOUT_SECONDS = 25
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _server_params() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "backend.app.mcp_server"],
        cwd=str(PROJECT_ROOT),
    )


def _text(result) -> str:
    blocks = getattr(result, "content", None) or []
    return "\n".join(t for t in (getattr(b, "text", "") for b in blocks) if t)


def _is_error(result) -> bool:
    return bool(getattr(result, "is_error", False) or getattr(result, "isError", False))


async def call_tool_async(name: str, arguments: dict, target=None) -> str:
    if name not in ALLOWED_TOOLS:
        raise PermissionError(f"Tool not allowed: {name}")

    async def _run() -> str:
        async with Client(target or _server_params()) as client:
            result = await client.call_tool(name, arguments)
        if _is_error(result):
            raise RuntimeError(_text(result) or "tool error")
        return _text(result)

    return await asyncio.wait_for(_run(), TIMEOUT_SECONDS)


def call_tool(name: str, arguments: dict, target=None) -> str:
    """Sync wrapper. Runs in a worker thread so it also works under FastAPI."""
    if name not in ALLOWED_TOOLS:
        raise PermissionError(f"Tool not allowed: {name}")
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(call_tool_async(name, arguments, target))).result()
