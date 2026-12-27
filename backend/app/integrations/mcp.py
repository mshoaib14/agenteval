"""MCP client for tool discovery and explicitly authorized test calls."""

from typing import Any

import httpx2
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client

from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.providers.base import ProviderError
from app.utils.outbound import guarded_client

MAX_TOOLS = 500


class McpClient:
    def __init__(self, url: str, token: str | None = None) -> None:
        self._url = url
        self._headers = {"User-Agent": "AgentEval/1.0"}
        if token:
            self._headers["Authorization"] = f"Bearer {token}"

    async def _with_client[T](self, action: Any) -> T:
        try:
            async with guarded_client(timeout=30, headers=self._headers) as http:
                transport = streamable_http_client(self._url, http_client=http)
                async with Client(transport, read_timeout_seconds=30) as client:
                    result: T = await action(client)
                    return result
        except AppError:
            raise
        except BaseExceptionGroup as group:
            raise _translate(_first(group)) from group
        except (MCPError, httpx2.HTTPError, OSError) as exc:
            raise _translate(exc) from exc

    async def discover(self) -> dict[str, Any]:
        async def action(client: Client) -> dict[str, Any]:
            tools: list[dict[str, Any]] = []
            cursor: str | None = None
            while True:
                page = await client.list_tools(cursor=cursor)
                tools += [describe_tool(tool.model_dump(by_alias=True, mode="json")) for tool in page.tools]
                cursor = page.next_cursor
                if not cursor or len(tools) >= MAX_TOOLS:
                    break
            info = client.server_info
            return {
                "server": {"name": info.name, "version": info.version} if info else {},
                "protocol_version": str(client.protocol_version),
                "tools": tools[:MAX_TOOLS],
            }

        return await self._with_client(action)

    async def call_tool(
        self, name: str, arguments: dict[str, Any], *, known: list[dict[str, Any]], allowed: list[str]
    ) -> dict[str, Any]:
        """Call a tool for a test. An administrator must have allowlisted it, and it must be read-only.

        Servers describe their own tools, so readOnlyHint alone is not trusted; the allowlist is the control.
        """
        tool = next((item for item in known if item["name"] == name), None)
        if tool is None:
            raise NotFoundError("That tool was not found on the last sync. Sync the server and try again.")
        if name not in allowed:
            raise ForbiddenError(f"{name} is not on this integration's list of tools allowed to run.")
        if not tool["read_only"]:
            raise ForbiddenError(f"{name} is not marked read-only by its server, so AgentEval will not run it.")

        async def action(client: Client) -> dict[str, Any]:
            result = await client.call_tool(name, arguments)
            return dict(result.model_dump(by_alias=True, mode="json", exclude_none=True))

        return await self._with_client(action)


def describe_tool(tool: dict[str, Any]) -> dict[str, Any]:
    """Reduce a server's tool to the fields AgentEval uses, with everything from the server length-capped."""
    annotations = tool.get("annotations") or {}
    return {
        "name": str(tool["name"])[:64],
        "description": str(tool.get("description") or "")[:2000],
        "parameters": tool.get("inputSchema") or {"type": "object", "properties": {}},
        # The protocol's default is "may modify", so a missing hint means not read-only.
        "read_only": annotations.get("readOnlyHint") is True,
        "destructive": annotations.get("destructiveHint") is not False and annotations.get("readOnlyHint") is not True,
    }


def _first(group: BaseExceptionGroup[BaseException]) -> BaseException:
    current: BaseException = group
    while isinstance(current, BaseExceptionGroup):
        current = current.exceptions[0]
    return current


def _translate(exc: BaseException) -> Exception:
    if isinstance(exc, AppError):
        return exc
    if isinstance(exc, httpx2.HTTPStatusError) and exc.response.status_code in (401, 403):
        return ProviderError("auth", "The MCP server rejected the token.")
    return ProviderError("connection", f"Could not talk to the MCP server: {exc or type(exc).__name__}")
