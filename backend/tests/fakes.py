"""Local stand-ins for third-party services, reached over real sockets through the guarded client."""

import asyncio
import json
import socket
from dataclasses import dataclass, field
from typing import Any

import uvicorn
from mcp.server import MCPServer
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route


@dataclass
class Recorded:
    path: str
    headers: dict[str, str]
    body: Any


@dataclass
class FakeServices:
    requests: list[Recorded] = field(default_factory=list)
    # Replies to use before the defaults: (status, JSON body), consumed in order, by service name.
    script: dict[str, list[tuple[int, Any]]] = field(default_factory=dict)
    delay: float = 0
    port: int = 0
    in_flight: int = 0
    peak: int = 0

    def reset(self) -> None:
        self.requests.clear()
        self.script.clear()
        self.delay, self.peak = 0, 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def seen(self, path: str) -> list[Recorded]:
        return [item for item in self.requests if item.path.startswith(path)]

    async def start(self) -> None:
        mcp = MCPServer("fake-crm")

        @mcp.tool(annotations={"readOnlyHint": True}, description="Find a contact by name.")
        def find_contact(name: str) -> str:
            return f"{name} is contact C-1"

        @mcp.tool(description="Delete a contact.")
        def delete_contact(contact_id: str) -> str:
            raise AssertionError("A write tool must never be called")

        mcp_app = mcp.streamable_http_app()
        app = Starlette(
            routes=[
                Route("/openai/chat/completions", self._handler("openai"), methods=["POST"]),
                Route("/openai/models", self._handler("models")),
                Route("/anthropic/v1/messages", self._handler("anthropic"), methods=["POST"]),
                Route("/anthropic/v1/models", self._handler("models")),
                Route("/agent", self._handler("agent"), methods=["POST"]),
                Route("/hook", self._handler("hook"), methods=["POST"]),
                Route("/redirect", self._redirect, methods=["GET", "POST"]),
                Route("/langfuse/{path:path}", self._handler("langfuse"), methods=["GET", "POST"]),
                Mount("/", mcp_app),
            ],
            lifespan=lambda _: mcp_app.router.lifespan_context(mcp_app),
        )
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        self.port = listener.getsockname()[1]
        self._server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="on"))
        self._task = asyncio.create_task(self._server.serve(sockets=[listener]))
        while not self._server.started:
            await asyncio.sleep(0.01)

    async def stop(self) -> None:
        self._server.should_exit = True
        self._server.force_exit = True
        await self._task

    async def _redirect(self, request: Request) -> Response:
        return Response(status_code=302, headers={"Location": "http://169.254.169.254/latest/meta-data"})

    def _handler(self, service: str) -> Any:
        async def handle(request: Request) -> Response:
            raw = await request.body()
            body = json.loads(raw) if raw else None
            self.requests.append(Recorded(request.url.path, dict(request.headers), body))
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
            try:
                if self.delay:
                    await asyncio.sleep(self.delay)
            finally:
                self.in_flight -= 1
            if self.script.get(service):
                status, reply = self.script[service].pop(0)
                return JSONResponse(reply, status_code=status)
            return JSONResponse(getattr(self, f"_{service}")(body))

        return handle

    def _models(self, _: Any) -> Any:
        return {"object": "list", "data": [{"id": "m1", "object": "model", "created": 1, "owned_by": "x"}]}

    def _openai(self, body: Any) -> Any:
        text = "Paris is the capital of France."
        if body.get("response_format"):
            text = json.dumps({"reasoning": "Matches the reference.", "grade": 5})
        return openai_reply(text)

    def _anthropic(self, body: Any) -> Any:
        text = "Paris is the capital of France."
        if body.get("output_config", {}).get("format"):
            text = json.dumps({"reasoning": "One detail is missing.", "grade": 4})
        return anthropic_reply([{"type": "text", "text": text}])

    def _agent(self, body: Any) -> Any:
        return {
            "output": f"You asked: {body['input']}",
            "contexts": [{"id": "d1", "text": "Some context."}],
            "tool_calls": [{"name": "search", "arguments": {"q": "x"}, "ok": True}],
            "usage": {"input_tokens": 12, "output_tokens": 7, "cost_usd": 0.002},
        }

    def _hook(self, _: Any) -> Any:
        return {"ok": True}

    def _langfuse(self, _: Any) -> Any:
        return {"data": [{"name": "demo"}]}


def openai_reply(text: str | None, tool_calls: list[dict[str, Any]] | None = None, **choice: Any) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": text}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 1,
        "model": "test-model",
        "choices": [
            {"index": 0, "message": message, "finish_reason": "tool_calls" if tool_calls else "stop", **choice}
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }


def anthropic_reply(content: list[dict[str, Any]], stop_reason: str = "end_turn", **extra: Any) -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-test",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 90, "output_tokens": 30},
        **extra,
    }
