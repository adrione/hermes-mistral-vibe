"""Image inputs on the native path: the real launcher and the real Vibe wheel against the local fake.

A base64 data-URL image on a user or tool message reaches Mistral as an `image_url` chunk; a model that answers
"Image input is not enabled for this model" gets the same request once more with each image replaced by a text
note, so a text-only model still answers.
"""
import json
import unittest

from test_contract_wire import OK_RESULT, VibeContractCase

# A 1x1 transparent PNG.
PNG = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA"
       "60e6kgAAAABJRU5ErkJggg==")
DATA_URL = f"data:image/png;base64,{PNG}"
REFUSAL = {"object": "error", "message": "Image input is not enabled for this model",
           "type": "invalid_request_error", "code": "3051"}
SENTENCE = REFUSAL["message"]
OMITTED = ("[Image omitted: this model on Mistral Vibe ACP cannot take images. "
           "If the image matters, tell the user to switch to a vision-capable model with /model.]")
LINK = "[Image omitted: it is a link or a file path, and this connection sends image data only.]"
TOO_LARGE = "[Image omitted: it is over the limit of 10 MiB of base64 data for one image.]"
ROLE = "[Image omitted: images can be sent in user messages and tool results only.]"
LIMIT = 10 * 1024 * 1024


def text(value):
    return {"type": "text", "text": value}


def image(url=DATA_URL):
    return {"type": "image_url", "image_url": {"url": url}}


def tool_call(call_id, arguments):
    return {"id": call_id, "type": "function", "function": {"name": "look", "arguments": arguments}}


def image_urls(post):
    """The image_url urls of every message of one recorded completion POST, in order."""
    found = []
    for message in (post["json"] or {}).get("messages") or []:
        content = message.get("content")
        if isinstance(content, list):
            found += [part["image_url"]["url"] for part in content
                      if isinstance(part, dict) and part.get("type") == "image_url"]
    return found


def texts(post):
    """Every text of every message of one recorded completion POST, joined."""
    out = []
    for message in (post["json"] or {}).get("messages") or []:
        content = message.get("content")
        if isinstance(content, str):
            out.append(content)
        elif isinstance(content, list):
            out += [part.get("text") or "" for part in content if isinstance(part, dict)]
    return "\n".join(out)


class ContractImagesTest(VibeContractCase):
    def complete_with(self, messages, stream=False):
        params = {"sessionId": self.session_id, "model": None, "messages": messages,
                  "tools": [], "toolChoice": None, "stream": stream}
        answer, _ = self.call("_hermes/v1/complete", params)
        return answer

    def user_image(self):
        return [{"role": "user", "content": [{"type": "text", "text": "What is in this image?"},
                                             {"type": "image_url", "image_url": {"url": DATA_URL}}]}]

    def test_user_image_reaches_mistral(self):
        self.open_session("text")
        for stream in (False, True):
            with self.subTest(stream=stream):
                answer = self.complete_with(self.user_image(), stream)
                self.assertNotIn("error", answer)
                post = self.fake.completion_posts()[-1]
                self.assertEqual(image_urls(post), [DATA_URL])
                self.assertIn("What is in this image?", texts(post))
        self.assertEqual(self.complete_with(self.user_image())["result"], OK_RESULT)

    def test_remote_url_is_not_fetched_or_forwarded(self):
        self.open_session("text")
        messages = [{"role": "user", "content": [{"type": "text", "text": "Look"},
                                                 {"type": "image_url",
                                                  "image_url": {"url": "https://example.invalid/x.png"}}]}]
        answer = self.complete_with(messages)
        self.assertNotIn("error", answer)
        post = self.fake.completion_posts()[-1]
        self.assertEqual(image_urls(post), [])
        self.assertEqual(post["json"]["messages"], [{"role": "user", "content": "Look\n" + LINK}])
        self.assertNotIn("example.invalid", json.dumps(self.fake.snapshot()))

    def test_image_refusal_retries_once_without_images(self):
        self.open_session("http_error")
        self.fake.error_status = 400
        self.fake.error_body = REFUSAL
        self.fake.error_times = 1
        answer = self.complete_with(self.user_image())
        self.assertNotIn("error", answer)
        self.assertEqual(answer["result"], OK_RESULT)
        first, second = self.fake.completion_posts()
        self.assertEqual(image_urls(first), [DATA_URL])
        self.assertEqual(image_urls(second), [])
        self.assertIn("Image omitted", texts(second))
        self.assertIn("What is in this image?", texts(second))

    def test_other_400_is_not_retried(self):
        self.open_session("http_error")
        self.fake.error_status = 400
        self.fake.error_body = {"object": "error", "message": "Bad request", "type": "invalid_request_error"}
        self.fake.error_times = 1
        answer = self.complete_with(self.user_image())
        self.assertIn("error", answer)
        self.assertEqual(len(self.fake.completion_posts()), 1)

    def sent(self, messages, stream=False):
        """The messages of the one request that a call sends."""
        before = len(self.fake.completion_posts())
        self.assertNotIn("error", self.complete_with(messages, stream))
        posts = self.fake.completion_posts()[before:]
        self.assertEqual(len(posts), 1)
        return posts[0]["json"]["messages"]

    def test_images_keep_their_place(self):
        """Texts and images reach Mistral in the order Hermes gave them, and an image alone brings no empty text."""
        self.open_session("text")
        mixed = [text("one"), image(), text("two"), text("three"), image(), text("four")]
        wire = [text("one"), image(), text("two\nthree"), image(), text("four")]
        cases = [("mixed", mixed, wire), ("image alone", [image()], [image()]),
                 ("empty text", [text(""), image()], [image()]), ("texts only", [text("a"), text("b")], "a\nb")]
        for stream in (False, True):
            for label, content, expected in cases:
                with self.subTest(case=label, stream=stream):
                    self.assertEqual(self.sent([{"role": "user", "content": content}], stream),
                                     [{"role": "user", "content": expected}])
                    messages = self.sent([
                        {"role": "user", "content": "go"},
                        {"role": "assistant", "content": None, "tool_calls": [tool_call("c1", "{}")]},
                        {"role": "tool", "tool_call_id": "c1", "content": content}], stream)
                    self.assertEqual(messages[2], {"role": "tool", "tool_call_id": "c1", "name": "look",
                                                   "content": expected})

    def test_an_image_in_another_role_leaves_a_note(self):
        self.open_session("text")
        for role in ("system", "assistant"):
            with self.subTest(role=role):
                messages = self.sent([{"role": role, "content": [text("r"), image()]}, {"role": "user", "content": "q"}])
                self.assertEqual(messages[0]["content"], "r\n" + ROLE)

    def test_large_images(self):
        """Four images at the limit arrive whole through the launcher's pipe; one over the limit leaves a note."""
        self.open_session("text")
        full = image("data:image/png;base64," + "A" * LIMIT)
        over = image("data:image/png;base64," + "A" * (LIMIT + 4))
        content = self.sent([{"role": "user", "content": [text("big"), full, full, full, full]}])[0]["content"]
        self.assertEqual(content[0], text("big"))
        self.assertEqual([part == full for part in content[1:]], [True] * 4)
        self.assertEqual(self.sent([{"role": "user", "content": [text("big"), over]}]),
                         [{"role": "user", "content": "big\n" + TOO_LARGE}])

    def test_the_eight_most_recent_images(self):
        """Vibe itself keeps the last eight images of a request and leaves its own note for the others."""
        self.open_session("text")
        content = self.sent([{"role": "user", "content": [image()] * 9}])[0]["content"]
        self.assertEqual([part["type"] for part in content], ["text"] + ["image_url"] * 8)
        self.assertIn("only the 8 most recent images are sent", content[0]["text"])

    def test_only_an_image_refusal_is_sent_again(self):
        """The sentence in another status, or outside the error message, causes no second request."""
        self.open_session("http_error")
        cases = [
            (400, REFUSAL, 2), (400, {"error": {"message": SENTENCE}}, 2), (400, {"detail": SENTENCE}, 2),
            (400, {"object": "error", "message": "Bad request", "param": f"messages: {SENTENCE}"}, 1),
            (422, {"detail": [{"loc": ["body"], "msg": "bad", "input": SENTENCE}]}, 1),
            (422, REFUSAL, 1), (403, REFUSAL, 1), (400, SENTENCE, 1),
        ]
        for status, body, expected in cases:
            with self.subTest(status=status, body=body):
                before = len(self.fake.completion_posts())
                self.fake.error_status, self.fake.error_body = status, body
                self.fake.error_times = self.fake.completions + 1
                answer = self.complete_with(self.user_image())
                self.assertEqual(len(self.fake.completion_posts()) - before, expected)
                if expected == 2:
                    self.assertEqual(answer["result"], OK_RESULT)
                else:
                    self.assertEqual(answer["error"]["data"]["backend"]["status"], status)

    def test_second_request_changes_the_images_only(self):
        """Reasoning, tool calls with any arguments, results, metadata and settings are those of the first request."""
        self.open_session("http_error")
        arguments = ['{"path": "a"}', '{"path": null, "list": [null, 1.50]}', "null", "[]", "{not json"]
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": [text("before"), image(), text("after")]},
            {"role": "assistant", "content": "calling", "reasoning_content": "thought",
             "tool_calls": [tool_call(f"c{number}", value) for number, value in enumerate(arguments)]},
            {"role": "tool", "tool_call_id": "c0", "content": [text("shot"), image()]},
        ] + [{"role": "tool", "tool_call_id": f"c{number}", "content": "plain"} for number in range(1, 5)]
        for stream in (False, True):
            with self.subTest(stream=stream):
                before = len(self.fake.completion_posts())
                self.fake.error_status, self.fake.error_body = 400, REFUSAL
                self.fake.error_times = self.fake.completions + 1
                self.assertNotIn("error", self.complete_with(messages, stream))
                posts = self.fake.completion_posts()[before:]
                self.assertEqual([len(image_urls(post)) for post in posts], [2, 0])
                first, second = (dict(post["json"]) for post in posts)
                one, two = first.pop("messages"), second.pop("messages")
                self.assertEqual(first, second)
                self.assertEqual([index for index, pair in enumerate(zip(one, two)) if pair[0] != pair[1]], [1, 3])
                self.assertEqual((len(one), len(two)), (8, 8))
                self.assertEqual(two[1]["content"], f"before\n\n{OMITTED}\n\nafter")
                self.assertEqual(two[3]["content"], f"shot\n\n{OMITTED}")
                headers = [{name: value for name, value in post["headers"].items() if name != "content-length"}
                           for post in posts]
                self.assertEqual(headers[0], headers[1])

    def test_refused_twice_ends_the_call(self):
        self.open_session("http_error")
        self.fake.error_status, self.fake.error_body = 400, REFUSAL
        answer = self.complete_with(self.user_image())
        self.assertEqual(answer["error"]["data"]["backend"]["message"], SENTENCE)
        self.assertEqual([len(image_urls(post)) for post in self.fake.completion_posts()], [1, 0])


if __name__ == "__main__":
    unittest.main()
