"""Opt-in structured completion on the already-authenticated Vibe ACP session."""
import asyncio
import base64
import json
import math
import re
from uuid import uuid4
from weakref import WeakValueDictionary

METHOD = "hermes/v1/complete"
# The note that takes the place of a part that is not sent: its cause in fixed words, never the link or the data.
# IMAGE_OMITTED is for the images a model refused; the others are decided here, before anything is sent.
IMAGE_OMITTED = ("[Image omitted: this model on Mistral Vibe ACP cannot take images. "
                 "If the image matters, tell the user to switch to a vision-capable model with /model.]")
IMAGE_LINK = "[Image omitted: it is a link or a file path, and this connection sends image data only.]"
IMAGE_TYPE = "[Image omitted: its type is not image/png, image/jpeg, image/webp or image/gif.]"
IMAGE_UNREADABLE = "[Image omitted: it holds no readable base64 data.]"
IMAGE_TOO_LARGE = "[Image omitted: it is over the limit of 10 MiB of base64 data for one image.]"
IMAGE_ROLE = "[Image omitted: images can be sent in user messages and tool results only.]"
PART_OMITTED = "[Content omitted: this connection sends text and image_url parts only.]"
_IMAGE_MIMES = ("image/png", "image/jpeg", "image/webp", "image/gif")
# The limit of Mistral that Vibe keeps to for one image, once encoded (MAX_ENCODED_IMAGE_BYTES in its
# _sandbox_helper module). Vibe checks it before the function this extension calls, so it is checked here too.
_IMAGE_MAX_B64 = 10 * 1024 * 1024
# Mistral's sentence for a model without image input, as Vibe's _refuses_image_input looks for it.
_IMAGE_REFUSAL = "image input is not enabled"


def image_block(part):
    """The Vibe image block of an `image_url` part, or the note that says why it is not sent. Opens no link or path."""
    value = part.get("image_url")
    url = value.get("url") if isinstance(value, dict) else value
    if not isinstance(url, str) or not url:
        return IMAGE_UNREADABLE
    if url[:5].lower() != "data:":
        return IMAGE_LINK
    head, _, body = url[5:].partition(",")
    mime, *options = head.lower().split(";")
    if not body or options[-1:] != ["base64"]:
        return IMAGE_UNREADABLE
    if mime not in _IMAGE_MIMES:
        return IMAGE_TYPE
    if len(body) > _IMAGE_MAX_B64:
        return IMAGE_TOO_LARGE
    try:
        base64.b64decode(body, validate=True)
    except ValueError:
        return IMAGE_UNREADABLE
    return {"type": "image", "data": body, "mime_type": mime}


def split_content(parts, role):
    """(text, blocks) of a message's content list: its texts joined by newlines, and its Vibe blocks in order.

    A part that is not sent leaves its note as a text. `blocks` is empty when no image is sent: the text alone then
    makes the message. Texts that follow each other are one block, and an empty one is left out.
    """
    runs = []  # an image block, or the list of the texts that follow each other
    for part in parts:
        kind = part.get("type") if isinstance(part, dict) else None
        if kind == "text":
            item = part["text"]
            if not isinstance(item, str):
                raise ValueError("Invalid message content")
        elif kind != "image_url":
            item = PART_OMITTED
        elif role not in ("user", "tool"):
            item = IMAGE_ROLE
        else:
            item = image_block(part)
        if isinstance(item, dict):
            runs.append(item)
        elif runs and isinstance(runs[-1], list):
            runs[-1].append(item)
        else:
            runs.append([item])
    text = "\n".join(item for run in runs if isinstance(run, list) for item in run)
    if not any(isinstance(run, dict) for run in runs):
        return text, []
    blocks = [run if isinstance(run, dict) else {"type": "text", "text": "\n".join(run)} for run in runs]
    return text, [block for block in blocks if block["type"] == "image" or block["text"]]


def image_refused(status, body):
    """Whether Mistral refused a request because it carried an image: Vibe's own rule (_refuses_image_input).

    A 400 whose error message holds the sentence. The same words elsewhere (another status, another field of the body,
    an echo of the conversation) say nothing about the model.
    """
    if status != 400 or not isinstance(body, str):
        return False
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return False
    if not isinstance(payload, dict):
        return False
    error = payload.get("error")
    message = next((text for text in (error.get("message") if isinstance(error, dict) else error,
                                      payload.get("message"), payload.get("detail"))
                    if isinstance(text, str) and text.strip()), "")
    return _IMAGE_REFUSAL in message.lower()

_timeout = asyncio.timeout  # tests replace this; every timeout of the extension goes through it
DEFAULT_TIMEOUTS = (120.0, 35.0, 120.0)
_AFFINITY = re.compile(r"[0-9a-f]{64}")
# r13b B10: the reasoning word Hermes sends -> the per-call route copy's request_thinking. Every value is a word
# Vibe 3.2.7 fits to a level the model offers (`lowest`: off where the model can stop, else its lowest level).
REQUEST_THINKING = {"none": "lowest", "minimal": "low", "low": "low", "medium": "medium", "high": "high",
                    "xhigh": "xhigh", "max": "max"}

# session id -> UnifiedHarnessBackendAdapter, filled by the __init__ wrapper install() adds (hook F).
_ADAPTERS = WeakValueDictionary()


def file_result_for_model(raw):
    """Re-encode the read_file display gutter as range metadata, not file text."""
    if not isinstance(raw, str):
        return raw
    try:
        result = json.loads(raw)
    except ValueError:
        return raw
    if (not isinstance(result, dict) or result.get("error") or result.get("success") is False
            or type(result.get("total_lines")) is not int or not isinstance(result.get("content"), str)
            or "first_content_line" in result):
        return raw
    parsed = [line.partition("|") for line in result["content"].split("\n")]
    prefix = parsed[0][0]
    if not prefix.isascii() or not prefix.isdecimal() or len(prefix) > 12:
        return raw
    start = int(prefix)
    if start < 1 or any(number != str(i) or not sep for i, (number, sep, _) in enumerate(parsed, start)):
        return raw
    # This is only the provider's projection. Hermes retains the original
    # numbered result, pagination, truncation markers and all other fields.
    result["content"] = "\n".join(text for _, _, text in parsed)
    result["first_content_line"] = start
    return json.dumps(result, ensure_ascii=False)


def prepare_messages(rows, message_type):
    messages = []
    tool_names = {}
    for row in rows:
        role = row["role"]
        content = row.get("content")
        if role == "assistant":
            for call in row.get("tool_calls") or ():
                if isinstance(call, dict) and isinstance(call.get("id"), str):
                    tool_names[call["id"]] = (call.get("function") or {}).get("name")
        elif role == "tool" and tool_names.get(row.get("tool_call_id")) == "read_file":
            content = file_result_for_model(content)
        blocks = []
        if isinstance(content, list):
            content, blocks = split_content(content, role)
        if content is not None and not isinstance(content, str):
            raise ValueError("Invalid message content")
        messages.append(message_type(
            role="system" if role == "developer" else role,
            content=content,
            name=row.get("name"),
            tool_call_id=row.get("tool_call_id"),
            tool_calls=row.get("tool_calls"),
            reasoning_content=row.get("reasoning_content") or row.get("reasoning"),
            blocks=blocks,
        ))
    return messages


def prepare_tools(rows, tool_type):
    tools = []
    for row in rows:
        function = row.get("function") or {}
        if function.get("name") == "read_file":
            description = (function.get("description") or "") + (
                " When first_content_line is present, the content field has no display gutter;"
                " use first_content_line as its starting line number. Otherwise, the LINE_NUM|"
                " prefix is metadata, not part of the file; omit it when returning the contents."
            )
            row = {**row, "function": {**function, "description": description}}
        tools.append(tool_type.model_validate(row))
    return tools


def resolve_timeouts(params):
    """(first_token, idle, total) seconds from params["timeouts"], each bounded, else the default."""
    raw = params.get("timeouts")
    if not isinstance(raw, dict):
        return DEFAULT_TIMEOUTS
    bounds = (("firstToken", 3600), ("idle", 3600), ("total", 86400))
    resolved = []
    for (key, limit), default in zip(bounds, DEFAULT_TIMEOUTS):
        value = raw.get(key)
        if (isinstance(value, (int, float)) and not isinstance(value, bool)
                and 1 <= value <= limit and math.isfinite(value)):
            resolved.append(float(value))
        else:
            resolved.append(default)
    return tuple(resolved)


def resolve_affinity(params):
    """params["affinity"] when it is exactly 64 lowercase hex characters, else None (never an error).

    The strict shape keeps any other text (a newline, a non-ASCII character) out of the x-affinity header.
    """
    value = params.get("affinity")
    if isinstance(value, str) and _AFFINITY.fullmatch(value):
        return value
    return None


def call_type_for(rows):
    """secondary_call when the last message is a tool result, as Vibe's own loop labels it; else main_call."""
    if isinstance(rows, list) and rows and isinstance(rows[-1], dict) and rows[-1].get("role") == "tool":
        return "secondary_call"
    return "main_call"


def _cut(value):
    """A str cut to its first 200 characters, else None."""
    return value[:200] if isinstance(value, str) else None


def backend_failure(exc, sdk_error):
    """{status, message, type, code} of a Mistral HTTP failure, else None.

    Reads only the status and the body text of the exception: never its headers, the request or the
    key, and never str(exc) (F5: it holds the whole body). Any body that does not parse to a JSON
    object counts as {}.
    """
    if sdk_error is None or not isinstance(exc, sdk_error):
        return None
    return _failure(getattr(exc, "status_code", None), getattr(exc, "body", None))


def stream_failure(exc, stream_error):
    """{status, message, type, code} of an error Mistral reported inside a started stream, else None.

    Reads only `.status` and `.body` (the error event's JSON) of a `stream_error` instance, with
    backend_failure's rules; never str(exc), which holds the provider's message.
    """
    if stream_error is None or not isinstance(exc, stream_error):
        return None
    return _failure(getattr(exc, "status", None), getattr(exc, "body", None))


def _failure(status, text):
    """{status, message, type, code} from a status and a body text (backend_failure's rules)."""
    if not (isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599):
        status = None
    body = {}
    if isinstance(text, str) and text:
        try:
            body = json.loads(text)
        except (ValueError, RecursionError):
            body = {}
    if not isinstance(body, dict):
        body = {}
    nested = body.get("error") if isinstance(body.get("error"), dict) else {}
    message = next((item for item in (body.get("message"), nested.get("message"), body.get("detail"))
                    if isinstance(item, str)), None)
    kind = next((item for item in (body.get("type"), nested.get("type")) if isinstance(item, str)), None)
    code = next((item for item in (body.get("code"), nested.get("code"))
                 if isinstance(item, (str, int)) and not isinstance(item, bool)), None)
    return {"status": status, "message": _cut(message), "type": _cut(kind),
            "code": None if code is None else _cut(str(code))}


def install(agent_class):
    """Hook F: Hermes' completions run on the session's own Vibe 3.2.7 unified runtime."""
    import dataclasses
    import functools
    from types import SimpleNamespace
    from typing import Literal

    import httpx2
    import pydantic
    from acp import RequestError
    from acp.schema import AgentMessageChunk, AgentThoughtChunk, TextContentBlock
    from mistralai.client.errors import MistralError
    from mistralai_vibe_local_harness.protocol import (
        RustCompletionResultToolCallPart,
        RustMessage,
        RustReasoningPart,
        RustReasoningTextContent,
        RustTextContentBlock,
        RustToolDefinition,
    )
    from mistralai_vibe_local_harness.vibe import ProviderAuthRequired
    from mistralai_vibe_local_harness.vibe.adapters.mistral import ProviderStreamError, execute_mistral_completion
    from vibe.acp.exceptions import InvalidRequestError
    from vibe.app_server._unified_harness_backend_adapter import UnifiedHarnessBackendAdapter

    RUNTIME_ERROR = "Hermes native completion requires Vibe's unified session runtime"

    class _AuthRequired(Exception):
        """Carries a ProviderAuthRequired (a frozen dataclass, not an exception) to the N7 boundary.

        The dataclass itself can neither be raised nor caught; this wrapper can. Its args stay empty
        so no text of the carried object reaches an answer or a traceback (F7).
        """

        def __init__(self, required):
            super().__init__()
            self.required = required

    class _StreamRestart(Exception):
        """Raised by the retry observer: the harness would retry a stream this call already got a delta of.

        It is raised inside the harness's `except` block for the failed attempt, so its `__context__` is that
        failure; the call answers that failure (N7), never this class. Its args stay empty.
        """

    class _ToolFunction(pydantic.BaseModel):
        name: str
        description: str = ""
        parameters: dict = {}

    class _ToolRow(pydantic.BaseModel):
        type: Literal["function"]
        function: _ToolFunction

    rust_message = pydantic.TypeAdapter(RustMessage)

    def _attr(obj, name):
        """Read an attribute of Vibe's runtime objects; a missing one is an invalid request, never AttributeError."""
        try:
            return getattr(obj, name)
        except AttributeError:
            raise InvalidRequestError(RUNTIME_ERROR) from None

    def _constant(value):
        def get():
            return value

        return get

    original_init = UnifiedHarnessBackendAdapter.__init__

    @functools.wraps(original_init)
    def registering_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        session_id = getattr(self, "session_id", None)
        if isinstance(session_id, str):
            _ADAPTERS[session_id] = self

    def no_mcp_discovery(self, *args, **kwargs):
        # F11: no MCP server of Vibe's config starts in native mode; Hermes owns the tool loop.
        return None

    original_extension = getattr(agent_class, "ext_method", None)

    async def complete(agent, params):
        # N5.1: the session's own unified-runtime adapter and its config, checked at call time.
        session = agent._get_session(params.get("sessionId"))
        adapter = _ADAPTERS.get(session.id)
        if adapter is None:
            raise InvalidRequestError(RUNTIME_ERROR)
        config = _attr(adapter, "_adapter_config")
        if not (dataclasses.is_dataclass(config) and not isinstance(config, type)):
            raise InvalidRequestError(RUNTIME_ERROR)
        if _attr(config, "backend") != "mistral":
            raise InvalidRequestError("Hermes native completion requires Vibe's Mistral backend")
        if params.get("model") not in (None, _attr(config, "active_model_alias")):
            raise InvalidRequestError("Vibe runtime did not activate the requested model")
        # N5.4: validation and conversion; every KeyError, TypeError and ValueError is an invalid request.
        try:
            rows = prepare_messages(params["messages"], SimpleNamespace)
            tool_rows = prepare_tools(params.get("tools") or [], _ToolRow)
            choice = params.get("toolChoice")
            if isinstance(choice, dict):
                name = choice["function"]["name"]
                if not any(row.function.name == name for row in tool_rows):
                    raise ValueError("Requested tool was not supplied")
                raise ValueError("Mistral Vibe cannot force a tool choice")
            if choice in ("required", "any"):
                raise ValueError("Mistral Vibe cannot force a tool choice")
            if choice not in (None, "auto", "none"):
                raise ValueError("Unsupported tool choice")
            messages = []
            tool_names = {}
            for row in rows:
                if row.role == "assistant":
                    parts = []
                    reasoning = row.reasoning_content
                    if isinstance(reasoning, str) and reasoning:
                        parts.append({"type": "reasoning",
                                      "content": [{"type": "text", "text": reasoning}]})
                    content = row.content
                    if isinstance(content, str) and content:
                        parts.append({"type": "text", "text": content})
                    for call in row.tool_calls or ():
                        call_id = call["id"]
                        function = call["function"]
                        raw = function["arguments"]
                        try:
                            value = json.loads(raw)
                        except ValueError as exc:
                            arguments = {"type": "invalid_json", "raw": raw, "error": str(exc)}
                        else:
                            arguments = {"type": "json", "raw": raw, "value": value}
                        parts.append({"type": "tool_call", "id": call_id,
                                      "name": function["name"], "arguments": arguments})
                        if isinstance(call_id, str) and isinstance(function, dict):
                            tool_names[call_id] = function.get("name")
                    if not parts:
                        parts.append({"type": "text", "text": ""})
                    messages.append(rust_message.validate_python(
                        {"role": "assistant", "content": parts}))
                elif row.role == "tool":
                    messages.append(rust_message.validate_python({
                        "role": "tool",
                        "tool_call_id": row.tool_call_id,
                        "name": tool_names.get(row.tool_call_id) or row.name or "tool",
                        "outcome": "success",
                        "content": row.blocks or ([{"type": "text", "text": row.content}]
                                                  if row.content else []),
                    }))
                else:
                    messages.append(rust_message.validate_python(
                        {"role": row.role,
                         "content": row.blocks or [{"type": "text", "text": row.content or ""}]}))
            tools_to_send = [] if choice == "none" else [
                RustToolDefinition(name=row.function.name,
                                   description=row.function.description,
                                   parameters=row.function.parameters)
                for row in tool_rows]
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidRequestError(str(exc)) from exc
        # N5.5: a per-call copy of the config; the session's own object is never changed.
        first_token, idle, total = resolve_timeouts(params)
        stream = params.get("stream") is True
        window = first_token if stream else total
        changes = {"retry_max_elapsed_time_s": min(
            _attr(config, "retry_max_elapsed_time_s"), max(0.0, window - 10.0))}
        affinity = resolve_affinity(params)
        if affinity is not None:
            changes["affinity_id"] = _constant(affinity)
        max_tokens = params.get("maxTokens")
        if (isinstance(max_tokens, int) and not isinstance(max_tokens, bool)
                and 1 <= max_tokens <= 1_000_000):
            changes["max_tokens"] = max_tokens
        # N2: every changed name must be an init field of the session's config, and the copy must succeed; else
        # the config is not Vibe's runtime config (never a TypeError or AttributeError out of the extension).
        if not set(changes) <= {field.name for field in dataclasses.fields(config) if field.init}:
            raise InvalidRequestError(RUNTIME_ERROR)
        try:
            call_config = dataclasses.replace(config, **changes)
        except (AttributeError, TypeError):
            raise InvalidRequestError(RUNTIME_ERROR) from None
        # N5.6.
        metadata = dict(_attr(config, "completion_metadata")(
            "agent", 1 if call_type_for(params["messages"]) == "secondary_call" else 0))
        metadata["message_id"] = str(uuid4())
        route = _attr(call_config, "active_model")
        # B1, B10: a temperature Hermes sends, from 0 to 1.5 (Mistral's bounds), and the reasoning word it sends go
        # on one per-call copy of the route; any other value leaves the route as it is. The session's route is
        # never changed.
        route_changes = {}
        temperature = params.get("temperature")
        if isinstance(temperature, (int, float)) and not isinstance(temperature, bool) and 0 <= temperature <= 1.5:
            route_changes["temperature"] = float(temperature)
        reasoning = params.get("reasoning")
        if isinstance(reasoning, str) and reasoning in REQUEST_THINKING:
            route_changes["request_thinking"] = REQUEST_THINKING[reasoning]
        if route_changes:
            # B2: every changed name must be an init field of Vibe's route, and the copy must succeed.
            if not (dataclasses.is_dataclass(route) and not isinstance(route, type)
                    and set(route_changes) <= {field.name for field in dataclasses.fields(route) if field.init}):
                raise InvalidRequestError(RUNTIME_ERROR)
            try:
                route = dataclasses.replace(route, **route_changes)
            except (AttributeError, TypeError):
                raise InvalidRequestError(RUNTIME_ERROR) from None
        # N9: which watchdog window is current, for the timeout error.
        bound, which = (first_token, "firstToken") if stream else (total, "total")
        stream_id = str(uuid4())
        delta_received = False

        async def on_delta(delta):
            nonlocal bound, which, delta_received
            text = _attr(delta, "text")
            reasoning = _attr(delta, "reasoning")
            tool_call = _attr(delta, "tool_call")
            if text or reasoning or tool_call:
                bound, which = idle, "idle"
                watchdog.reschedule(asyncio.get_running_loop().time() + idle)
                delta_received = True
            if reasoning:
                await agent.client.session_update(session_id=session.id, update=AgentThoughtChunk(
                    session_update="agent_thought_chunk", message_id=stream_id,
                    content=TextContentBlock(type="text", text=reasoning)))
            if text:
                await agent.client.session_update(session_id=session.id, update=AgentMessageChunk(
                    session_update="agent_message_chunk", message_id=stream_id,
                    content=TextContentBlock(type="text", text=text)))
            if tool_call:
                # A tool-call delta still resets the stall watchdog; the client shows a keepalive.
                await agent.client.session_update(session_id=session.id, update=AgentThoughtChunk(
                    session_update="agent_thought_chunk", message_id=stream_id,
                    content=TextContentBlock(type="text", text="inference in progress")))

        async def on_retry(retry):
            # The harness replays a restarted stream from its first delta through on_delta (mistral.py:141, 271-277),
            # and a retry backoff after a delta would run inside the idle window (N10): once this call has received
            # a delta of any kind, the failure that caused the retry ends the call instead.
            if retry is not None and delta_received:
                raise _StreamRestart()

        has_images = any(row.blocks for row in rows)
        outgoing = messages

        def without_images():
            """The messages with a note in place of each image; a message that holds none stays the same object."""
            result = []
            for message in messages:
                if any(block.type == "image" for block in message.content):
                    message = message.model_copy(update={"content": [
                        RustTextContentBlock(text=IMAGE_OMITTED) if block.type == "image" else block
                        for block in message.content]})
                result.append(message)
            return result

        async def send(snapshot, harness_config):
            return await execute_mistral_completion(
                outgoing, tools_to_send, harness_config, snapshot, route,
                stream=stream, metadata=metadata, on_retry=on_retry if stream else None,
                on_delta=on_delta if stream else None)

        async def run_harness(snapshot, harness_config):
            nonlocal outgoing
            try:
                try:
                    return await send(snapshot, harness_config)
                except (MistralError, ProviderStreamError) as exc:
                    # A model that takes no image refused the request before any delta: it goes once more, a note in
                    # place of each image. A 401 replay after that keeps the notes, so no image is sent twice.
                    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
                    if (not has_images or outgoing is not messages or delta_received
                            or not image_refused(status, getattr(exc, "body", None))):
                        raise
                outgoing = without_images()
                # E4: like a 401 replay, the second send's retries end 10 s before the same window ends.
                return await send(snapshot, dataclasses.replace(harness_config, retry_max_elapsed_time_s=min(
                    harness_config.retry_max_elapsed_time_s, max(0.0, window_end - loop.time() - 10.0))))
            except _StreamRestart as restart:
                cause = restart.__context__
                if isinstance(cause, Exception):
                    # The failure that caused the retry, mapped by the N7 boundary like any other.
                    raise cause from None
                raise

        async def attempt():
            # N6: the credential comes from the config's own protocol, never from _credential_wait.
            credentials = _attr(config, "credentials")
            credential = await _attr(credentials, "resolve")()
            if isinstance(credential, ProviderAuthRequired):
                raise _AuthRequired(credential)
            try:
                return await run_harness(credential, call_config)
            except MistralError as exc:
                if getattr(exc, "status_code", None) != 401:
                    raise
                # N6: a 401 is replayed once, and only against a different credential revision.
                # Only .revision is read, compared, never output; token and headers are never touched.
                await _attr(credentials, "reject")(
                    observed_revision=_attr(credential, "revision"), reason="http_unauthorized")
                second = await _attr(credentials, "resolve")()
                if isinstance(second, ProviderAuthRequired):
                    raise exc
                if _attr(second, "revision") == _attr(credential, "revision"):
                    raise exc
                # E4: the replay's retries end 10 s before the same window ends (a copy of the first copy).
                replay_config = dataclasses.replace(call_config, retry_max_elapsed_time_s=min(
                    call_config.retry_max_elapsed_time_s, max(0.0, window_end - loop.time() - 10.0)))
                return await run_harness(second, replay_config)

        # E4: the end of the window the retry budget comes from, taken once before the watchdog starts; a 401
        # replay keeps only what is left of it.
        loop = asyncio.get_running_loop()
        window_end = loop.time() + window
        try:
            if stream:
                async with _timeout(first_token) as watchdog:
                    result = await attempt()
            else:
                async with _timeout(total) as watchdog:
                    result = await attempt()
        except httpx2.TransportError as exc:
            raise RequestError.internal_error(
                {"details": "Network error",
                 "backend": {"status": None, "message": "Network error", "type": None, "code": None}}
            ) from exc
        except TimeoutError as exc:
            # E1: only the extension's own watchdog is answered as a timeout; any other TimeoutError (Vibe's
            # StreamStalledError among them) goes unchanged to the generic boundary of extension().
            if not watchdog.expired():
                raise
            error = InvalidRequestError(f"Mistral Vibe sent no completion progress for {bound:g} seconds")
            error.data = {"timeout": which, "seconds": bound}
            raise error from exc
        except _AuthRequired as exc:
            raise RequestError.internal_error(
                {"details": "Mistral Vibe sign-in required",
                 "backend": {"status": 401, "message": "Mistral Vibe sign-in required",
                             "type": "vibe_auth_required",
                             "code": _cut(getattr(exc.required, "reason", None))}})
        except MistralError as exc:
            status = getattr(exc, "status_code", None)
            if not (isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599):
                raise
            raise RequestError.internal_error(
                {"details": "Mistral API error", "backend": backend_failure(exc, MistralError)}
            ) from exc
        except ProviderStreamError as exc:
            # B3: an error Mistral reported inside a started stream keeps its status, as a MistralError does.
            status = getattr(exc, "status", None)
            if not (isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599):
                raise
            raise RequestError.internal_error(
                {"details": "Mistral API error", "backend": stream_failure(exc, ProviderStreamError)}
            ) from exc
        # N8: the answer.
        parts = _attr(result, "parts")
        usage = _attr(result, "usage")
        finish = _attr(result, "finish_reason")
        if usage is None:
            raise InvalidRequestError("Vibe backend returned no accounted completion")
        texts = []
        reasoning_texts = []
        tool_calls = []
        for part in parts:
            if isinstance(part, RustTextContentBlock):
                texts.append(_attr(part, "text"))
            elif isinstance(part, RustReasoningPart):
                for item in _attr(part, "content"):
                    if isinstance(item, RustReasoningTextContent):
                        reasoning_texts.append(_attr(item, "text"))
            elif isinstance(part, RustCompletionResultToolCallPart):
                tool_calls.append({"id": _attr(part, "id"), "type": "function",
                                   "function": {"name": _attr(part, "name"),
                                                "arguments": _attr(part, "arguments_json")}})
        message = {}
        content = "".join(texts)
        if content:
            message["content"] = content
        reasoning_content = "".join(reasoning_texts)
        if reasoning_content:
            message["reasoning_content"] = reasoning_content
        if tool_calls:
            message["tool_calls"] = tool_calls
        return {"message": message,
                "model": _attr(config, "active_model_alias"),
                "usage": {"prompt_tokens": _attr(usage, "input_tokens"),
                          "completion_tokens": _attr(usage, "output_tokens"),
                          "cached_tokens": _attr(usage, "cached_input_tokens")},
                "finishReason": {"stop": "stop", "length": "length", "content_filter": "content_filter",
                                 "tool_call": "tool_calls"}.get(finish)}

    async def extension(self, method, params):
        if method != METHOD:
            if original_extension is None:
                raise RequestError.method_not_found(f"_{method}")
            return await original_extension(self, method, params)
        try:
            return await complete(self, params)
        except RequestError:
            # InvalidRequestError and Vibe's own RequestErrors (SessionNotFoundError) pass unchanged.
            raise
        except Exception as exc:
            # F7: no text of the exception reaches the answer, and nothing is printed or logged here.
            raise RequestError.internal_error(
                {"details": f"Hermes native completion failed ({type(exc).__name__})"}) from exc

    async def reject_prompt(self, *args, **kwargs):
        raise InvalidRequestError("The Vibe agent loop is disabled: Hermes owns the tool loop")

    UnifiedHarnessBackendAdapter.__init__ = registering_init
    UnifiedHarnessBackendAdapter._start_mcp_discovery = no_mcp_discovery
    agent_class.ext_method = extension
    agent_class.prompt = reject_prompt
