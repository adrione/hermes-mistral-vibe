"""Image inputs in the extension, on the installed Vibe wheel: which refusal is an image refusal (Vibe's own rule), and
what the one second send without images keeps, spends and does when something else goes wrong.

The harness's execute_mistral_completion is replaced by a recorder, as in test_vibe_native3, whose helpers are borrowed.
"""
import asyncio
import importlib
import json
import unittest
from unittest.mock import patch

import test_vibe_native3 as native3

PNG = "iVBORw0KGgo="
SENTENCE = "Image input is not enabled for this model"
REFUSAL = {"object": "error", "message": SENTENCE, "type": "invalid_request_error", "code": "3051"}


def text(value):
    return {"type": "text", "text": value}


def image():
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + PNG}}


def call(call_id, arguments):
    return {"id": call_id, "type": "function", "function": {"name": "look", "arguments": arguments}}


# A conversation with images in a user message and in a tool result, reasoning, and tool calls whose arguments are
# ordinary, null inside, null, a list and not JSON.
CONVERSATION = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": [text("before"), image(), text("after")]},
    {"role": "assistant", "content": "calling", "reasoning_content": "thought", "tool_calls": [
        call("c1", '{"path": "a"}'), call("c2", '{"path": null, "list": [null, 1.50]}'), call("c3", "null"),
        call("c4", "[]"), call("c5", "{not json")]},
    {"role": "tool", "tool_call_id": "c1", "content": [text("shot"), image()]},
    {"role": "tool", "tool_call_id": "c2", "content": "plain"},
    {"role": "tool", "tool_call_id": "c3", "content": ""},
    {"role": "tool", "tool_call_id": "c4", "content": [image()]},
    {"role": "tool", "tool_call_id": "c5", "content": None},
    {"role": "user", "content": "and?"},
]
WITH_IMAGES = [1, 3, 6]


def setUpModule():
    global VNC, FAILURE, COMPLETION, RequestError
    native3.setUpModule()
    VNC = importlib.import_module("vibe_native_completion")
    FAILURE = importlib.import_module("mistralai_vibe_local_harness.vibe.adapters._provider_failure")
    COMPLETION = importlib.import_module("mistralai_vibe_local_harness.vibe._completion")
    RequestError = importlib.import_module("acp").RequestError


class ImagesTest(unittest.TestCase):
    setUp = native3.VibeNative3Test.setUp
    default_result = native3.VibeNative3Test.default_result
    reset = native3.VibeNative3Test.reset
    make_snapshot = native3.VibeNative3Test.make_snapshot
    sdk_error = native3.VibeNative3Test.sdk_error
    call = native3.VibeNative3Test.call

    async def recorder(self, messages, tools, config, credential, route, *, stream=True, metadata=None,
                       on_retry=None, on_delta=None, malformed=None):
        """Stands for execute_mistral_completion: records the call, then plays the next step of self.answers (an
        exception to raise, a function to await with on_delta and on_retry, or a result)."""
        self.calls.append({"messages": list(messages), "tools": tools, "config": config, "credential": credential,
                           "route": route, "stream": stream, "metadata": metadata, "malformed": malformed})
        step = self.answers.pop(0) if self.answers else self.default_result()
        if callable(step):
            step = await step(on_delta, on_retry)
        if isinstance(step, BaseException):
            raise step
        return step

    def refusal(self):
        return self.sdk_error(400, REFUSAL)

    def kinds(self, index):
        """The types of the content blocks of each message of one recorded call."""
        return [[block.type for block in message.content] for message in self.calls[index]["messages"]]

    def images_sent(self, index):
        return sum(kinds.count("image") for kinds in self.kinds(index))

    def failure(self, **params):
        """The error data of a call that must fail."""
        with self.assertRaises(RequestError) as ctx:
            self.call(messages=CONVERSATION, **params)
        return ctx.exception.data

    def test_the_rule_is_vibes_own(self):
        """image_refused answers what Vibe's _refuses_image_input answers, for the two errors that carry a body."""
        bodies = [
            json.dumps(REFUSAL), json.dumps({"error": {"message": SENTENCE}}), json.dumps({"error": SENTENCE}),
            json.dumps({"detail": SENTENCE}), json.dumps({"message": SENTENCE.upper()}),
            json.dumps({"message": f"  Error: {SENTENCE}. "}), json.dumps({"error": {"message": " "}, "detail": SENTENCE}),
            json.dumps({"error": {"message": 3}, "message": SENTENCE}), json.dumps({"error": None, "message": SENTENCE}),
            # The sentence outside the error message: an echo of the request, or another message first.
            json.dumps({"message": "Bad request", "param": SENTENCE}),
            json.dumps({"error": {"message": "Bad request", "param": SENTENCE}}),
            json.dumps({"error": {"message": "Bad request"}, "message": SENTENCE}),
            json.dumps({"error": "Bad request", "detail": SENTENCE}),
            json.dumps({"message": "Bad request", "detail": SENTENCE}),
            json.dumps({"detail": [{"loc": ["body"], "msg": SENTENCE, "input": SENTENCE}]}),
            json.dumps({"message": "Images are not enabled"}), json.dumps({"message": ""}), json.dumps([SENTENCE]),
            json.dumps(SENTENCE), SENTENCE, "", "{" + SENTENCE,
        ]
        statuses = [400, 401, 403, 404, 413, 422, 429, 500]
        answers = []
        for body in bodies:
            for status in statuses:
                response = native3.httpx2.Response(
                    status, content=body.encode(), request=native3.httpx2.Request("POST", "http://127.0.0.1/v1"))
                for error in (native3.SDKError("API error occurred", response),
                              FAILURE.ProviderStreamError("failed", status, body=body)):
                    with self.subTest(status=status, body=body, error=type(error).__name__):
                        expected = COMPLETION._refuses_image_input(FAILURE.read_provider_failure(error))
                        self.assertIs(VNC.image_refused(status, error.body), expected)
                        answers.append(expected)
        self.assertEqual((len(bodies), len(answers), sum(answers)), (22, 352, 18))
        for status, body in ((None, json.dumps(REFUSAL)), (400, None), (400, json.dumps(REFUSAL).encode()),
                             ("400", json.dumps(REFUSAL)), (400, "[" * 100_000)):
            with self.subTest(status=status, body=str(body)[:60]):
                self.assertIs(VNC.image_refused(status, body), False)

    def test_second_send_changes_the_images_only(self):
        """The refused request goes once more: the same call, the same message objects, but a note in place of each
        image in the three messages that hold one."""
        for stream in (False, True):
            with self.subTest(stream=stream):
                self.reset(answers=[self.refusal()])
                result = self.call(messages=CONVERSATION, stream=stream, affinity="a" * 64)
                self.assertEqual(result["message"], {"content": "done"})
                self.assertEqual(len(self.calls), 2)
                first, second = self.calls
                self.assertEqual((self.images_sent(0), self.images_sent(1)), (3, 0))
                self.assertEqual(self.kinds(0)[1], ["text", "image", "text"])
                self.assertEqual(len(first["messages"]), len(CONVERSATION))
                self.assertEqual(len(second["messages"]), len(CONVERSATION))
                for index, (one, two) in enumerate(zip(first["messages"], second["messages"])):
                    if index not in WITH_IMAGES:
                        self.assertIs(one, two)
                        continue
                    self.assertIs(type(one), type(two))
                    self.assertEqual([block.text if block.type == "text" else "image" for block in one.content],
                                     [block.text if block.text != VNC.IMAGE_OMITTED else "image"
                                      for block in two.content])
                    self.assertEqual(one.model_dump(exclude={"content"}), two.model_dump(exclude={"content"}))
                for key in ("tools", "credential", "route", "stream", "metadata", "malformed"):
                    self.assertEqual(first[key], second[key], key)
                self.assertEqual(self.credentials.calls, 1)
                self.assertEqual(self.credentials.rejects, [])

    def test_a_stream_error_before_any_delta_counts_too(self):
        body = json.dumps(REFUSAL)
        self.reset(answers=[FAILURE.ProviderStreamError(SENTENCE, 400, body=body)])
        self.assertEqual(self.call(messages=CONVERSATION, stream=True)["message"], {"content": "done"})
        self.assertEqual([self.images_sent(index) for index in range(len(self.calls))], [3, 0])
        self.reset(answers=[FAILURE.ProviderStreamError(SENTENCE, None, body=body)])
        self.assertEqual(self.failure(stream=True),
                         {"details": "Hermes native completion failed (ProviderStreamError)"})
        self.assertEqual(len(self.calls), 1)

    def test_one_second_send_at_most(self):
        """A second refusal, or any other error of the second send, ends the call with that error."""
        cases = [("refused again", self.refusal(), 400, SENTENCE),
                 ("server error", self.sdk_error(500, {"message": "Internal failure"}), 500, "Internal failure")]
        for label, error, status, message in cases:
            for stream in (False, True):
                with self.subTest(case=label, stream=stream):
                    self.reset(answers=[self.refusal(), error])
                    data = self.failure(stream=stream)
                    self.assertEqual((data["backend"]["status"], data["backend"]["message"]), (status, message))
                    self.assertEqual([self.images_sent(index) for index in range(len(self.calls))], [3, 0])

    def test_no_second_send_without_an_image(self):
        self.reset(answers=[self.refusal()])
        with self.assertRaises(RequestError) as ctx:
            self.call(messages=[{"role": "user", "content": SENTENCE}])
        self.assertEqual(ctx.exception.data["backend"]["status"], 400)
        self.assertEqual(len(self.calls), 1)

    def test_nothing_is_sent_again_after_a_delta(self):
        """Once Hermes got a delta, a refusal ends the call, raised as it is or announced as a retry."""
        refusal = self.refusal()

        async def raised(on_delta, on_retry):
            await on_delta(native3.ProviderStreamDelta(text="Hel"))
            raise refusal

        async def announced(on_delta, on_retry):
            await on_delta(native3.ProviderStreamDelta(text="Hel"))
            try:
                raise refusal
            except native3.SDKError:
                await on_retry(object())

        for step in (raised, announced):
            with self.subTest(step=step.__name__):
                self.reset(answers=[step])
                self.assertEqual(self.failure(stream=True)["backend"]["message"], SENTENCE)
                self.assertEqual(len(self.calls), 1)

    def test_a_401_around_the_second_send(self):
        """A refused image is never sent again: a 401 replay after the second send keeps the notes, and a replay that
        meets the refusal first gets its one second send."""
        rev1, rev2 = self.make_snapshot("rev1"), self.make_snapshot("rev2")

        def unauthorized():
            return self.sdk_error(401, {"detail": "Unauthorized"})

        cases = [("401 at the second send", [self.refusal(), unauthorized()], [3, 0, 0], [rev1, rev1, rev2]),
                 ("401 at the first send", [unauthorized(), self.refusal()], [3, 3, 0], [rev1, rev2, rev2])]
        for label, answers, images, credentials in cases:
            with self.subTest(case=label):
                self.reset(answers=answers, items=[rev1, rev2])
                self.assertEqual(self.call(messages=CONVERSATION)["message"], {"content": "done"})
                self.assertEqual([self.images_sent(index) for index in range(len(self.calls))], images)
                self.assertEqual([entry["credential"].revision for entry in self.calls],
                                 [credential.revision for credential in credentials])
                self.assertEqual(len(self.credentials.rejects), 1)
        with self.subTest(case="refused after the replay"):
            self.reset(answers=[self.refusal(), unauthorized(), self.refusal()], items=[rev1, rev2])
            self.assertEqual(self.failure()["backend"]["status"], 400)
            self.assertEqual([self.images_sent(index) for index in range(len(self.calls))], [3, 0, 0])

    def test_retry_bound_of_the_second_send(self):
        """The second send's retries end with what is left of the window of the call, never below zero."""
        async def slow_refusal(on_delta, on_retry):
            await asyncio.sleep(0.3)
            raise self.refusal()

        cases = [("streamed", True, {"firstToken": 13, "idle": 35, "total": 600}, 3.0, (1.8, 2.71)),
                 ("non-streamed", False, {"firstToken": 120, "idle": 35, "total": 13}, 3.0, (1.8, 2.71)),
                 ("nothing left", True, {"firstToken": 10, "idle": 35, "total": 600}, 0.0, (0.0, 0.0))]
        for label, stream, timeouts, first, (low, high) in cases:
            with self.subTest(case=label):
                self.reset(answers=[slow_refusal])
                self.call(messages=CONVERSATION, stream=stream, timeouts=timeouts)
                bounds = [entry["config"].retry_max_elapsed_time_s for entry in self.calls]
                self.assertEqual(len(bounds), 2)
                self.assertEqual(bounds[0], first)
                self.assertGreaterEqual(bounds[1], low)
                self.assertLessEqual(bounds[1], high)
                self.assertEqual(self.config.retry_max_elapsed_time_s, 300.0)

    def test_cancelled_during_the_second_send(self):
        """A cancelled call stays cancelled: no third send, no task left."""
        async def main():
            entered, never = asyncio.Event(), asyncio.Event()

            async def blocked(on_delta, on_retry):
                entered.set()
                await never.wait()

            self.reset(answers=[self.refusal(), blocked])
            with patch.object(VNC, "_timeout", native3.no_timeout):
                task = asyncio.create_task(self.agent.ext_method(native3.METHOD, {
                    "sessionId": "s1", "messages": CONVERSATION}))
                await asyncio.wait_for(entered.wait(), 10.0)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertEqual(asyncio.all_tasks(), {asyncio.current_task()})

        asyncio.run(main())
        self.assertEqual([self.images_sent(index) for index in range(len(self.calls))], [3, 0])


if __name__ == "__main__":
    unittest.main()
