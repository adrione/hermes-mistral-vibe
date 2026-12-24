"""Image inputs on the native path: the real launcher and the real Vibe wheel against the local fake.

A base64 data-URL image on a user or tool message reaches Mistral as an `image_url` chunk; a model that answers
"Image input is not enabled for this model" gets the same request once more with each image replaced by a text
note, so a text-only model still answers.
"""
import unittest

from test_contract_wire import OK_RESULT, VibeContractCase

# A 1x1 transparent PNG.
PNG = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA"
       "60e6kgAAAABJRU5ErkJggg==")
DATA_URL = f"data:image/png;base64,{PNG}"
REFUSAL = {"object": "error", "message": "Image input is not enabled for this model",
           "type": "invalid_request_error", "code": "3051"}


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
        self.assertIn("Image omitted", texts(post))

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


if __name__ == "__main__":
    unittest.main()
