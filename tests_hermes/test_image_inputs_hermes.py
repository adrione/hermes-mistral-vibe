"""What Hermes does with an attached image for this provider, under Hermes' runtime Python: the README's sentence on
`supports_vision`. Vibe names no model that takes images and the plugin declares none, so `agent.image_input_mode:
native` alone leaves the image to Hermes, which replaces it with a description before the plugin is called."""
import unittest
from unittest.mock import patch

from agent.image_routing import decide_image_input_mode
from agent.vision_message_prep import VisionMessagePrepMixin

PROVIDER = "mistral-acp"
MODEL = "mistral-large-4-0"
IMAGE = {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}


class Agent(VisionMessagePrepMixin):
    provider = PROVIDER
    model = MODEL
    requested_provider = PROVIDER

    def _prepare_audio_for_route(self, api_messages):
        return api_messages

    def _preprocess_anthropic_content(self, content, role):
        return "a description"


class ImageInputsHermesTest(unittest.TestCase):
    def test_what_sends_the_image_to_the_model(self):
        native = {"agent": {"image_input_mode": "native"}}
        by_model = {"providers": {PROVIDER: {"models": {MODEL: {"supports_vision": True}}}}}
        cases = [
            ("default", {}, "text", False),
            ("native alone", native, "native", False),
            ("under model", {"model": {"supports_vision": True}}, "native", True),
            ("under providers", by_model, "native", True),
            ("native and under providers", {**native, **by_model}, "native", True),
            ("another model", {"providers": {PROVIDER: {"models": {"other": {"supports_vision": True}}}}}, "text", False),
        ]
        self.assertEqual(len(cases), 6)
        for label, config, mode, kept in cases:
            with self.subTest(case=label), patch("hermes_cli.config.load_config", return_value=config):
                messages = [{"role": "user", "content": [{"type": "text", "text": "see"}, IMAGE]}]
                self.assertEqual(decide_image_input_mode(PROVIDER, MODEL, config, requested_provider=PROVIDER), mode)
                sent = Agent()._prepare_messages_for_non_vision_model(messages)
                self.assertEqual(sent[0]["content"], messages[0]["content"] if kept else "a description")


if __name__ == "__main__":
    unittest.main()
