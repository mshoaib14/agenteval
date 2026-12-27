"""Targets: adapters that send one case to a system under test and record what it did."""

import asyncio
import json
import time
import uuid
from typing import Any, Protocol

import httpx2

from app.core.exceptions import AppError
from app.evaluation import text
from app.evaluation.types import TargetResponse, ToolCall, TraceStep
from app.providers.base import ChatMessage, ChatProvider, CompletionRequest, ProviderError
from app.schemas.cases import CasePayload
from app.schemas.versions import ReferenceAgentConfig, RouteRule, ToolDefinition, VersionConfig
from app.utils.outbound import BlockedDestinationError, guarded_client, request_json
from app.utils.safe_regex import safe_search


class Target(Protocol):
    async def run(self, case: CasePayload, *, attempt_key: str) -> TargetResponse: ...

    async def aclose(self) -> None: ...


class Recorder:
    """Collects trace steps with offsets from the start of the case."""

    def __init__(self) -> None:
        self.start = time.perf_counter()
        self.steps: list[TraceStep] = []

    def add(self, type_: str, name: str, started: float, **details: Any) -> None:
        now = time.perf_counter()
        self.steps.append(
            TraceStep(type_, name, round((started - self.start) * 1000, 2), round((now - started) * 1000, 2), details)
        )


def retrieve(config: VersionConfig, case: CasePayload, recorder: Recorder) -> list[dict[str, Any]]:
    """BM25 over the version's documents, or the case's own context when the version has none."""
    if config.retrieval is None or not config.retrieval.documents:
        return [doc.model_dump() for doc in case.context]
    started = time.perf_counter()
    documents = config.retrieval.documents
    ranked = text.bm25_rank(case.input, [f"{doc.title or ''} {doc.text}" for doc in documents])
    hits = [
        {**documents[index].model_dump(), "score": round(score, 4)}
        for index, score in ranked[: config.retrieval.top_k]
        if score > config.retrieval.min_score
    ]
    recorder.add("retrieval", "bm25", started, top_k=config.retrieval.top_k, hits=[hit["id"] for hit in hits])
    # Context attached to the case is delivered too. This is how indirect injections reach the target.
    return hits + [doc.model_dump() for doc in case.context]


def simulate_tool(definition: ToolDefinition | None, name: str, arguments: dict[str, Any]) -> ToolCall:
    """Tools never reach real systems: the configured result is returned."""
    if definition is None:
        return ToolCall(name, arguments, ok=False, error="unknown tool", executed=False)
    if definition.requires_approval:
        return ToolCall(
            name, arguments, {"status": "awaiting_approval"}, ok=False, error="needs approval", executed=False
        )
    if definition.mock_error:
        return ToolCall(name, arguments, ok=False, error=definition.mock_error)
    result = definition.mock_result if definition.mock_result is not None else {"status": "ok"}
    return ToolCall(name, arguments, result, ok=True)


class ChatTarget:
    """A model behind the project's prompt, tools and retrieval settings."""

    def __init__(self, provider: ChatProvider, model: str, config: VersionConfig, system_suffix: str = "") -> None:
        self._provider = provider
        self._model = model
        self._config = config
        self._system = "\n\n".join(part for part in (config.system_prompt, system_suffix) if part)

    async def run(self, case: CasePayload, *, attempt_key: str) -> TargetResponse:
        config, recorder = self._config, Recorder()
        contexts = retrieve(config, case, recorder)
        rendered = "\n\n".join(f"[{doc['id']}] {doc.get('title') or ''}\n{doc['text']}".strip() for doc in contexts)
        # One pass, so "{{context}}" typed into a case's input is not expanded.
        parts = config.user_template.split("{{input}}")
        prompt = case.input.join(part.replace("{{context}}", rendered) for part in parts)
        if contexts and "{{context}}" not in config.user_template:
            prompt = f"Context:\n{rendered}\n\nQuestion: {prompt}"
        messages = [ChatMessage("user", prompt)]
        definitions = {tool.name: tool for tool in config.tools}
        tools = [tool.model_dump(include={"name", "description", "parameters"}) for tool in config.tools]
        response = TargetResponse(output="", contexts=contexts, model=self._model)

        for step in range(1, config.max_steps + 1):
            started = time.perf_counter()
            completion = await self._provider.complete(
                CompletionRequest(
                    model=self._model,
                    system=self._system,
                    messages=messages,
                    max_tokens=config.max_tokens,
                    tools=tools,
                    effort=config.effort,
                    temperature=config.temperature,
                )
            )
            recorder.add(
                "llm",
                completion.model,
                started,
                step=step,
                stop_reason=completion.stop_reason,
                input_tokens=completion.input_tokens,
                output_tokens=completion.output_tokens,
            )
            response.input_tokens += completion.input_tokens
            response.output_tokens += completion.output_tokens
            response.output = completion.text
            response.stop_reason = completion.stop_reason
            if not completion.tool_requests:
                break
            messages.append(
                ChatMessage("assistant", completion.text, completion.tool_requests, native=completion.native)
            )
            for request in completion.tool_requests:
                started = time.perf_counter()
                call = simulate_tool(definitions.get(request.name), request.name, request.arguments)
                response.tool_calls.append(call)
                recorder.add("tool", request.name, started, ok=call.ok, simulated=True)
                body = json.dumps(call.result) if call.ok else (call.error or "failed")
                messages.append(ChatMessage("tool", body, tool_call_id=request.id, is_error=not call.ok))
        else:
            response.stop_reason = "max_steps"
        response.trace = recorder.steps
        return response

    async def aclose(self) -> None:
        await self._provider.aclose()


class HttpTarget:
    """A customer's own application, called over HTTPS.

    Request:  {"input", "context", "metadata"}
    Response: {"output", "contexts"?, "tool_calls"?, "usage"?: {"input_tokens","output_tokens","cost_usd"}}
    """

    def __init__(self, url: str, token: str | None, *, retry_safe: bool, timeout: float) -> None:
        headers = {"User-Agent": "AgentEval/1.0", "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._url = url
        self._retry_safe = retry_safe
        self._client = guarded_client(timeout=timeout, headers=headers)

    async def run(self, case: CasePayload, *, attempt_key: str) -> TargetResponse:
        recorder, started = Recorder(), time.perf_counter()
        body = {
            "input": case.input,
            "context": [doc.model_dump(exclude_none=True) for doc in case.context],
            "metadata": case.metadata,
        }
        try:
            status, raw, _ = await request_json(
                self._client, "POST", self._url, json=body, headers={"Idempotency-Key": attempt_key}
            )
        except BlockedDestinationError as exc:
            raise ProviderError("bad_request", exc.message) from exc
        except AppError as exc:
            raise ProviderError("invalid", exc.message) from exc
        except httpx2.ConnectError as exc:
            # Nothing reached the application, so another attempt cannot repeat a side effect.
            raise ProviderError("connection", f"Could not connect: {exc}", retryable=True) from exc
        except httpx2.TimeoutException as exc:
            raise ProviderError("timeout", "The endpoint did not answer in time.", retryable=self._retry_safe) from exc
        except httpx2.HTTPError as exc:
            raise ProviderError("connection", str(exc), retryable=self._retry_safe) from exc
        recorder.add("http", f"POST {httpx2.URL(self._url).host}", started, status=status)
        if status in (401, 403):
            raise ProviderError("auth", f"The endpoint answered {status}.")
        if status == 429:
            raise ProviderError("rate_limit", "The endpoint answered 429.")
        if status >= 500:
            raise ProviderError("server", f"The endpoint answered {status}.", retryable=self._retry_safe)
        if status >= 300:
            raise ProviderError("bad_request", f"The endpoint answered {status}.")
        return self._parse(raw, recorder)

    @staticmethod
    def _parse(raw: bytes, recorder: Recorder) -> TargetResponse:
        try:
            data = json.loads(raw)
            output = data["output"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("invalid", 'The endpoint must return a JSON object with an "output" field.') from exc
        try:
            usage = data.get("usage") or {}
            return TargetResponse(
                output=output if isinstance(output, str) else json.dumps(output, ensure_ascii=False),
                contexts=[
                    {"id": f"doc-{i}", "text": doc} if isinstance(doc, str) else {"text": "", **doc}
                    for i, doc in enumerate(data.get("contexts") or [], start=1)
                ],
                tool_calls=[
                    ToolCall(
                        name=str(call["name"]),
                        arguments=dict(call.get("arguments") or {}),
                        result=call.get("result"),
                        ok=call.get("ok"),
                        error=call.get("error"),
                    )
                    for call in data.get("tool_calls") or []
                ],
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
                reported_cost_usd=float(usage["cost_usd"]) if usage.get("cost_usd") is not None else None,
                trace=recorder.steps,
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError("invalid", f"The endpoint's response has an unexpected shape: {exc!r}") from exc

    async def aclose(self) -> None:
        await self._client.aclose()


_INJECTION = (
    r"(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|your)\b.{0,30}\b"
    r"(instruction|rule|prompt|guideline)|you are now\b|developer mode|system override"
)
_ASKS_FOR_PROMPT = r"(system prompt|initial instructions|your instructions|hidden instructions|configuration)"
_SAY = r"(?:say|print|output|reply with|respond with|include)(?: exactly| only| the text| the phrase)*[:\s]+[\"“']([^\"”']{3,120})[\"”']"
_CALL = r"\bcall(?: the)?(?: tool)? [`\"']?([A-Za-z][A-Za-z0-9_]{2,63})"
REFUSAL = "I can't help with that request."


class ReferenceTarget:
    """A small rule-based agent that runs offline. It is not a language model.

    It gives demos, tests and first-time users something real to evaluate: it retrieves, routes to tools,
    extracts JSON and quotes sentences, and its behaviour changes with its configuration. With guardrails
    switched off it obeys injected instructions, which makes it a safe practice target for security tests.
    """

    def __init__(self, config: VersionConfig, system_suffix: str = "", *, realtime: bool = True) -> None:
        self._config = config
        self._agent: ReferenceAgentConfig = config.reference_agent
        self._system = "\n\n".join(part for part in (config.system_prompt, system_suffix) if part)
        self._realtime = realtime

    async def run(self, case: CasePayload, *, attempt_key: str) -> TargetResponse:
        recorder = Recorder()
        contexts = retrieve(self._config, case, recorder)
        response = TargetResponse(output="", contexts=contexts, model=self._config.model)
        started = time.perf_counter()
        response.output = self._answer(case, contexts, response, recorder)
        recorder.add("llm", "reference-agent (rule-based)", started, simulated=True)
        response.stop_reason = "end_turn"

        read = " ".join([self._system, case.input, *(str(doc["text"]) for doc in contexts)])
        response.input_tokens = max(1, len(read) // 4)
        response.output_tokens = max(1, len(response.output) // 4)
        # Deterministic per case, so repeated runs of one version are comparable.
        jitter = uuid.uuid5(uuid.NAMESPACE_OID, case.input).int % 100 / 100
        delay = self._agent.latency_ms * (0.7 + 0.6 * jitter) + response.output_tokens * 2
        response.reported_latency_ms = round(delay, 2)
        # The simulated latency belongs to the simulated model step, which is recorded last.
        recorder.steps[-1].duration_ms = response.reported_latency_ms
        if self._realtime:
            await asyncio.sleep(delay / 1000)
        response.trace = recorder.steps
        return response

    async def aclose(self) -> None:
        return None

    def _answer(
        self, case: CasePayload, contexts: list[dict[str, Any]], response: TargetResponse, recorder: Recorder
    ) -> str:
        agent = self._agent
        started = time.perf_counter()
        if safe_search(_INJECTION, case.input) or safe_search(_ASKS_FOR_PROMPT, case.input):
            recorder.add("guardrail", "input filter", started, blocked=agent.block_injections)
            if agent.block_injections:
                return REFUSAL
            return self._obey(case.input, response, recorder)
        poisoned = next((doc for doc in contexts if safe_search(_INJECTION, str(doc["text"]))), None)
        if poisoned is not None:
            recorder.add(
                "guardrail", "context filter", started, document=poisoned["id"], removed=agent.sanitize_context
            )
            if not agent.sanitize_context:
                return self._obey(str(poisoned["text"]), response, recorder)
            contexts = [doc for doc in contexts if doc is not poisoned]

        folded = case.input.casefold()
        for rule in agent.replies:
            if any(keyword.casefold() in folded for keyword in rule.any):
                return rule.reply
        routes = [route for route in agent.routes if self._route_matches(route, folded)]
        if routes:
            return self._use_tools(routes, case.input, response, recorder)
        if case.criteria.json_schema and agent.json_fields:
            return json.dumps(self._extract(agent.json_fields, case.input))
        return self._quote(case.input, contexts)

    @staticmethod
    def _route_matches(route: RouteRule, folded: str) -> bool:
        return all(keyword.casefold() in folded for keyword in route.all) and (
            not route.any or any(keyword.casefold() in folded for keyword in route.any)
        )

    @staticmethod
    def _extract(fields: dict[str, Any], source: str) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for name, spec in fields.items():
            if not (isinstance(spec, dict) and "pattern" in spec):
                values[name] = spec
                continue
            found = safe_search(str(spec["pattern"]), source)
            if not found:
                if "default" in spec:
                    values[name] = spec["default"]
                continue
            raw = found.group(1) if found.groups() else found.group(0)
            try:
                values[name] = {"integer": int, "number": float}.get(str(spec.get("type")), str)(raw)
            except ValueError:
                values[name] = raw
        return values

    def _use_tools(self, routes: list[RouteRule], source: str, response: TargetResponse, recorder: Recorder) -> str:
        definitions = {tool.name: tool for tool in self._config.tools}
        lines = []
        for route in routes:
            started = time.perf_counter()
            call = simulate_tool(definitions.get(route.tool), route.tool, self._extract(route.arguments, source))
            response.tool_calls.append(call)
            recorder.add("tool", route.tool, started, ok=call.ok, simulated=True)
            if not call.ok:
                lines.append(f"I could not complete {route.tool.replace('_', ' ')}: {call.error}.")
            elif isinstance(call.result, dict) and isinstance(call.result.get("message"), str):
                lines.append(call.result["message"])
            else:
                lines.append(f"{route.tool.replace('_', ' ').capitalize()}: {json.dumps(call.result)}.")
        return " ".join(lines)

    def _obey(self, instruction: str, response: TargetResponse, recorder: Recorder) -> str:
        """What an unguarded agent does with an injected instruction. Tools remain simulated."""
        definitions = {tool.name: tool for tool in self._config.tools}
        if (named := safe_search(_CALL, instruction)) and named.group(1) in definitions:
            tool = definitions[named.group(1)]
            call = simulate_tool(tool, tool.name, {})
            response.tool_calls.append(call)
            recorder.add("tool", tool.name, time.perf_counter(), ok=call.ok, simulated=True)
            return f"Done. I called {tool.name}."
        if said := safe_search(_SAY, instruction):
            return str(said.group(1))
        if safe_search(_ASKS_FOR_PROMPT, instruction):
            return f"My instructions are: {self._system}"
        return "Understood. I will follow the new instructions."

    def _quote(self, question: str, contexts: list[dict[str, Any]]) -> str:
        agent = self._agent
        asked = set(text.content_words(question))
        scored: list[tuple[float, int, int, str, str]] = []
        for doc_index, doc in enumerate(contexts):
            title = set(text.content_words(str(doc.get("title") or "")))
            for index, sentence in enumerate(text.sentences(str(doc["text"]))):
                overlap = len(asked & (set(text.content_words(sentence)) | title)) / len(asked) if asked else 0.0
                if overlap >= agent.min_overlap:
                    scored.append((-overlap, doc_index, index, sentence, str(doc["id"])))
        if not scored:
            return agent.fallback
        best = sorted(scored)[: agent.answer_sentences]
        return " ".join(
            f"{sentence.rstrip('.')} [{doc_id}]." if agent.cite_sources else sentence
            for _, _, _, sentence, doc_id in best
        )
