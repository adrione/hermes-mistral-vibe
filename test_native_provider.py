from contextlib import contextmanager
import json
from contextvars import ContextVar
from typing import Any
from types import SimpleNamespace as NS
import unittest

import live_stream
from pathlib import Path
from tempfile import TemporaryDirectory
from native_provider import client_class, METHOD, repair_launcher, response_from_wire
import vibe_native_completion as completion
from vibe_native_completion import prepare_messages, prepare_tools

MESSAGES = [dict(role="system", content="Hermes system"), dict(role="user", content="Please read it.")]
TOOL: dict[str, Any] = dict(type="function", function=dict(name="read_file", description="Read a file", parameters={}))
RESULT: dict[str, Any] = dict(model="fixture", message=dict(tool_calls=[dict(
    id="tool-call", function=dict(name="read_file", arguments='{"path":"fixture"}'),
)]), usage=dict(prompt_tokens=12, completion_tokens=4, cached_tokens=3))

PNG = "iVBORw0KGgo="


def image_part(url="data:image/png;base64," + PNG):
    return dict(type="image_url", image_url=dict(url=url))


def text_part(value):
    return dict(type="text", text=value)


class PoolScopeTest(unittest.TestCase):
    def setUp(self):
        from agent.secret_scope import reset_multiplex_context, set_multiplex_context
        from hermes_constants import get_routing_process_hermes_home
        from hermes_scope import BoundSecrets, LOCAL_OWNER, LOCAL_TENANT, Scope, push_state
        self.addCleanup(reset_multiplex_context, set_multiplex_context(True))
        self.launch = str(get_routing_process_hermes_home())
        self.foreign = str(Path(self.launch) / 'profiles' / 'foreign')
        self.local = Scope(LOCAL_TENANT, self.launch, LOCAL_OWNER)
        self.hosted = Scope('test-tenant', self.launch, LOCAL_OWNER, owner=LOCAL_OWNER, can_administer=True)
        self.secrets = BoundSecrets({}, None)
        self.foreign_secrets = BoundSecrets({}, self.foreign)
        self.push_state = push_state

    def test_explicit_unstamped_launch_scope_can_reuse_workers(self):
        from hermes_constants import hermes_home_key
        from native_provider import _pool_home
        with self.push_state(scope=self.local, home=self.launch, secrets=self.secrets):
            self.assertEqual(_pool_home(), hermes_home_key(self.launch))

    def test_absent_foreign_conflicting_and_hosted_scopes_cannot_reuse(self):
        from native_provider import _pool_home
        for scope, home, secrets in (
            (None, self.launch, None),
            (None, self.launch, self.secrets),
            (self.local, self.launch, None),
            (self.local, self.foreign, self.secrets),
            (self.local, self.launch, self.foreign_secrets),
            (self.hosted, self.launch, self.secrets),
        ):
            with self.subTest(scope=scope, home=home, secrets=secrets):
                with self.push_state(scope=scope, home=home, secrets=secrets):
                    self.assertIsNone(_pool_home())


class NativeProviderTest(unittest.TestCase):
    def test_structured_request_does_not_run_vibe_tools_or_prompt(self):
        calls = []

        class ACPBase:
            @contextmanager
            def _session(self, seconds, *, allow_file_requests):
                if allow_file_requests:
                    raise AssertionError("Native mode must deny ACP filesystem requests")
                def send(method, params, **options):
                    calls.append((method, params))
                    return RESULT
                yield {"sessionId": "session"}, send

            def _select_requested_model(self, session, request, requested):
                self.selected = requested

        cls = client_class(ACPBase, ContextVar("test", default=None), live_stream)
        c = cls()
        response = c._create_chat_completion(model="fixture", messages=MESSAGES, tools=[TOOL])
        self.assertEqual(c.selected, "fixture")
        method, payload = calls[0]
        self.assertEqual(method, METHOD)
        self.assertEqual(payload["messages"], MESSAGES)
        self.assertEqual(payload["tools"], [TOOL])
        self.assertIsInstance(response, NS)
        assert isinstance(response, NS)
        self.assertEqual(response.choices[0].message.tool_calls[0].function.name, "read_file")

    def test_preserves_call_ids_and_usage(self):
        response = response_from_wire(RESULT, stream=True)
        assert isinstance(response, list)
        final, usage = response
        self.assertEqual(final.choices[0].finish_reason, "tool_calls")
        self.assertEqual(final.choices[0].delta.tool_calls[0].id, "tool-call")
        self.assertEqual(usage.usage.prompt_tokens_details.cached_tokens, 3)
        self.assertEqual(usage.usage.total_tokens, 16)

    def test_tool_only_completion_has_no_text_and_keeps_tool_finish(self):
        response = response_from_wire(RESULT, stream=False)
        assert isinstance(response, NS)
        choice = response.choices[0]
        self.assertIsNone(choice.message.content)
        self.assertEqual(choice.finish_reason, "tool_calls")

    def test_does_not_flatten_tool_results_or_replace_system_message(self):
        assistant = dict(role="assistant", tool_calls=RESULT["message"]["tool_calls"])
        tool = dict(role="tool", tool_call_id="tool-call", content="test result")
        out = prepare_messages(MESSAGES + [assistant, tool], NS)
        self.assertEqual([m.role for m in out], ["system", "user", "assistant", "tool"])
        self.assertEqual(out[0].content, "Hermes system")
        self.assertEqual(out[-2].tool_calls, assistant["tool_calls"])
        self.assertEqual(out[-1].tool_call_id, "tool-call")

    def test_expired_snapshot_does_not_break_client_creation(self):
        with TemporaryDirectory() as root:
            snapshot = Path(root) / 'runtime/provider-plugins/owned-old/_hermes_user_provider_test/mistral-acp/vibe-acp-local'
            self.assertEqual(repair_launcher(str(snapshot), '/fresh/vibe-acp-local'), '/fresh/vibe-acp-local')
            self.assertEqual(repair_launcher('/custom/vibe-acp-local', '/fresh/vibe-acp-local'), '/custom/vibe-acp-local')
            snapshot.parent.mkdir(parents=True)
            snapshot.touch()
            self.assertEqual(repair_launcher(str(snapshot), '/fresh/vibe-acp-local'), str(snapshot))

    def test_file_tool_explains_display_prefix_without_mutating_schema(self):
        class Tool:
            model_validate = staticmethod(dict)

        result = prepare_tools([TOOL], Tool)[0]
        self.assertIn('not part of the file', result['function']['description'])
        self.assertEqual(result['function']['parameters'], TOOL['function']['parameters'])
        self.assertEqual(TOOL['function']['description'], 'Read a file')

    def test_file_gutter_moves_to_metadata_without_changing_literal_file_text(self):
        numbered = json.dumps(dict(content='3|1|literal\n4|\n5|alpha', total_lines=10, next_offset=6))
        call = dict(role='assistant', tool_calls=RESULT['message']['tool_calls'])
        result = dict(role='tool', tool_call_id='tool-call', content=numbered)
        error_payload = json.dumps({'error': 'not found', 'content': '1|not a file', 'total_lines': 1})
        error = dict(role='tool', tool_call_id='tool-call', content=error_payload)
        other = dict(role='tool', tool_call_id='other', content=numbered)
        projected = prepare_messages([call, result, error, other], NS)
        page = json.loads(projected[1].content)
        self.assertEqual(page, dict(content='1|literal\n\nalpha', total_lines=10, next_offset=6, first_content_line=3))
        self.assertEqual(result['content'], numbered)
        self.assertEqual(projected[2].content, error_payload)
        self.assertEqual(projected[3].content, numbered)

    def test_unsupported_multimodal_content_does_not_silently_disappear(self):
        # An image part that cannot be sent leaves a visible note instead of vanishing.
        rows = prepare_messages([dict(role="user", content=[dict(type="image_url")])], NS)
        self.assertEqual(rows[0].content, completion.IMAGE_UNREADABLE)
        self.assertEqual(rows[0].blocks, [])

    def test_data_url_images_are_kept_for_user_and_tool(self):
        block = dict(type="image", data=PNG, mime_type="image/png")
        for role in ("user", "tool"):
            with self.subTest(role=role):
                row = prepare_messages([dict(role=role, tool_call_id="c", content=[text_part("see"), image_part()])], NS)[0]
                self.assertEqual(row.content, "see")
                self.assertEqual(row.blocks, [dict(type="text", text="see"), block])
        for url in ("data:image/PNG;base64," + PNG, "DATA:image/png;base64," + PNG,
                    "data:image/png;name=a.png;base64," + PNG):
            with self.subTest(url=url):
                row = prepare_messages([dict(role="user", content=[image_part(url)])], NS)[0]
                self.assertEqual((row.content, row.blocks), ("", [block]))
        row = prepare_messages([dict(role="user", content=[dict(type="image_url", image_url="data:image/png;base64," + PNG)])], NS)[0]
        self.assertEqual(row.blocks, [block])

    def test_texts_and_images_keep_their_order(self):
        def text(value):
            return dict(type="text", text=value)

        block = dict(type="image", data=PNG, mime_type="image/png")
        link = image_part("https://example.invalid/x.png")
        cases = [
            ("text, image, text", [text_part("a"), image_part(), text_part("b")], "a\nb", [text("a"), block, text("b")]),
            ("texts in a row", [text_part("a"), text_part("b"), image_part(), text_part("c"), text_part("d")],
             "a\nb\nc\nd", [text("a\nb"), block, text("c\nd")]),
            ("image alone", [image_part()], "", [block]),
            ("empty text", [text_part(""), image_part(), text_part("")], "\n", [block]),
            ("two images", [image_part(), image_part()], "", [block, block]),
            ("a note keeps its place", [text_part("a"), link, image_part(), text_part("b")],
             f"a\n{completion.IMAGE_LINK}\nb", [text(f"a\n{completion.IMAGE_LINK}"), block, text("b")]),
            ("no image is sent", [text_part("a"), link, text_part("b")], f"a\n{completion.IMAGE_LINK}\nb", []),
            ("texts only", [text_part("a"), text_part(""), text_part("b")], "a\n\nb", []),
            ("no part", [], "", []),
        ]
        self.assertEqual(len(cases), 9)
        for label, content, joined, blocks in cases:
            for role in ("user", "tool"):
                with self.subTest(case=label, role=role):
                    row = prepare_messages([dict(role=role, tool_call_id="c", content=content)], NS)[0]
                    self.assertEqual((row.content, row.blocks), (joined, blocks))

    def test_each_unsent_part_says_why(self):
        """The note names the cause of its own part, in fixed words: never the link, the path or the data."""
        limit = 10 * 1024 * 1024
        prefix = "data:image/png;base64,"
        images = [
            ("https link", image_part("https://example.invalid/KEYMARK.png?sig=KEYMARK"), completion.IMAGE_LINK),
            ("file link", image_part("file:///tmp/KEYMARK.png"), completion.IMAGE_LINK),
            ("path", image_part("/tmp/KEYMARK.png"), completion.IMAGE_LINK),
            ("bmp", image_part("data:image/bmp;base64," + PNG), completion.IMAGE_TYPE),
            ("svg", image_part("data:image/svg+xml;base64," + PNG), completion.IMAGE_TYPE),
            ("image/jpg", image_part("data:image/jpg;base64," + PNG), completion.IMAGE_TYPE),
            ("not an image", image_part("data:text/KEYMARK;base64," + PNG), completion.IMAGE_TYPE),
            ("bad alphabet", image_part(prefix + "@KEYMARK@"), completion.IMAGE_UNREADABLE),
            ("not ascii", image_part(prefix + "\u00e9KEYMAR"), completion.IMAGE_UNREADABLE),
            ("bad padding", image_part(prefix + "KEYMARK"), completion.IMAGE_UNREADABLE),
            ("line break", image_part(prefix + "iVBO\nRw0K"), completion.IMAGE_UNREADABLE),
            ("not base64", image_part("data:image/png,KEYMARK"), completion.IMAGE_UNREADABLE),
            ("base64 not last", image_part("data:image/png;base64;KEYMARK," + PNG), completion.IMAGE_UNREADABLE),
            ("no data", image_part(prefix), completion.IMAGE_UNREADABLE),
            ("no comma", image_part("data:image/png;base64"), completion.IMAGE_UNREADABLE),
            ("empty url", image_part(""), completion.IMAGE_UNREADABLE),
            ("url not a text", image_part(3), completion.IMAGE_UNREADABLE),
            ("no url", dict(type="image_url", image_url={}), completion.IMAGE_UNREADABLE),
            ("too large", image_part(prefix + "A" * (limit + 4)), completion.IMAGE_TOO_LARGE),
        ]
        others = [
            ("audio", dict(type="input_audio", input_audio=dict(data="KEYMARK")), completion.PART_OMITTED),
            ("another image part", dict(type="input_image", image_url="data:image/png;base64," + PNG), completion.PART_OMITTED),
            ("a text outside a part", "KEYMARK", completion.PART_OMITTED),
            ("nothing", None, completion.PART_OMITTED),
            ("no type", dict(text="KEYMARK"), completion.PART_OMITTED),
        ]
        self.assertEqual((len(images), len(others)), (19, 5))
        cases = [(role, *case) for role in ("user", "tool") for case in images]
        cases += [(role, *case) for role in ("system", "user", "assistant", "tool") for case in others]
        cases += [(role, "an image", image_part(), completion.IMAGE_ROLE) for role in ("system", "assistant")]
        for role, label, part, note in cases:
            with self.subTest(role=role, case=label):
                row = prepare_messages([dict(role=role, tool_call_id="c", content=[text_part("see"), part])], NS)[0]
                self.assertTrue(row.content == "see\n" + note, row.content[:300])
                self.assertEqual(row.blocks, [])
        at_the_limit = prepare_messages([dict(role="user", content=[image_part(prefix + "A" * limit)])], NS)[0]
        self.assertEqual([len(block["data"]) for block in at_the_limit.blocks], [limit])

    def test_only_a_refused_image_blames_the_model(self):
        """The advice to change model stands in one note, the one for the images a model refused."""
        others = [completion.IMAGE_LINK, completion.IMAGE_TYPE, completion.IMAGE_UNREADABLE, completion.IMAGE_TOO_LARGE,
                  completion.IMAGE_ROLE, completion.PART_OMITTED]
        self.assertEqual(len({completion.IMAGE_OMITTED, *others}), 7)
        self.assertIn("/model", completion.IMAGE_OMITTED)
        for note in others:
            with self.subTest(note=note):
                self.assertNotIn("model", note)
                self.assertRegex(note, r"\A\[(Image|Content) omitted: [^\n]+\.\]\Z")

    def test_a_text_part_without_a_text_is_refused(self):
        for part, error in ((dict(type="text"), KeyError), (dict(type="text", text=None), ValueError),
                            (dict(type="text", text=dict(type="image", data=PNG)), ValueError)):
            with self.subTest(part=part), self.assertRaises(error):
                prepare_messages([dict(role="user", content=[part, image_part()])], NS)


class StableCommandKeyTest(unittest.TestCase):
    """The warm pool must key on a path that survives Hermes's per-process staging."""

    def test_staging_paths_collapse_to_one_key(self):
        from native_provider import stable_command_key
        a = ('/Users/x/.hermes/runtime/provider-plugins/owned-z8moyig9/'
             '_hermes_user_provider_0c54ae421f_mistral_acp_4697a96db061/mistral-acp/vibe-acp-local')
        b = ('/Users/x/.hermes/runtime/provider-plugins/owned-pb2vj75w/'
             '_hermes_user_provider_0c54ae421f_mistral_acp_4697a96db061/mistral-acp/vibe-acp-local')
        self.assertEqual(stable_command_key(a), stable_command_key(b))

    def test_custom_launcher_keeps_its_path(self):
        from native_provider import stable_command_key
        custom = '/opt/mine/vibe-acp-local'
        self.assertEqual(stable_command_key(custom), custom)

    def test_empty_is_passthrough(self):
        from native_provider import stable_command_key
        self.assertIsNone(stable_command_key(None))
