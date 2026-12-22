"""Hermes-side tests of the reasoning levels the plugin declares, under Hermes v1.0.7's runtime Python.

The plugin is loaded under its own module name and registers `mistral-acp`. No test starts Vibe: the memo of the
model discovery is filled by hand, as `discover_models` leaves it, and `_discover` is a recorder that fails the test
if anything calls it. Hermes' `hermes_bootstrap` module is replaced by a stub before Hermes' agent is imported: the
real one acts on the live install.
"""
import dataclasses
import importlib
import importlib.util
import socket
import sys
import threading
import time
import types
import unittest
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
PLUGIN_NAME = "mistral_acp_levels_hermes"
SLUG = "mistral-acp"
BASE_URL = "process://mistral-vibe-native"
HOME = "levels-home"
LEVELS = {
    "mistral-large-4-0": ("low", "medium", "high"),
    "mistral-5-0-flash": ("low", "high", "max"),
    "mistral-5-0-nano": ("low", "high", "max"),
    "mistral-medium-latest": ("none", "high"),
    "zai-glm-5-3": ("low", "high", "max"),
    "zai-glm-5-3-flash": ("low", "high", "max"),
    "deepseek-v4-1-flash-1017": ("none", "low", "high", "max"),
}
SETUP = {model: tuple(level for level in levels if level != "none") for model, levels in LEVELS.items()}
ROWS = tuple({"id": model, "label": model, "levels": levels} for model, levels in LEVELS.items())
UNKNOWN = "unknown-model-x"
CONTEXT = {"mistral-large-4-0": 400000, "mistral-5-0-flash": 400000, "mistral-5-0-nano": 400000,
           "mistral-medium-latest": 262144, "zai-glm-5-3": 400000, "zai-glm-5-3-flash": 400000,
           "deepseek-v4-1-flash-1017": 400000}
FULL_SETUP = ["minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
FULL_MENU = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
# agent.reasoning_effort -> the `reasoning` word of the plugin's ACP payload (None: no `reasoning`), as on r13b's R7.
SETTINGS = {"": None, "none": "none", "minimal": "minimal", "low": "low", "medium": "medium", "high": "high",
            "xhigh": "xhigh", "max": "max", "ultra": "max", "hgih": None}
RESULT = {"message": {"content": "OK"}, "usage": {"prompt_tokens": 5, "completion_tokens": 1, "cached_tokens": 0}}

plugin = None


def setUpModule():
    global plugin
    if "hermes_bootstrap" not in sys.modules:
        stub = types.ModuleType("hermes_bootstrap")
        stub._happy_eyeballs_create_connection = socket.create_connection
        sys.modules["hermes_bootstrap"] = stub
    spec = importlib.util.spec_from_file_location(PLUGIN_NAME, ROOT / "__init__.py",
                                                  submodule_search_locations=[str(ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[PLUGIN_NAME] = module
    spec.loader.exec_module(module)
    plugin = module


def tearDownModule():
    for name in [n for n in sys.modules if n == PLUGIN_NAME or n.startswith(PLUGIN_NAME + ".")]:
        sys.modules.pop(name)


def recording_client():
    """The plugin's client class over a recording ACP session (no Vibe); returns (client, recorded payloads)."""
    payloads = []

    class RecordingACP:
        @contextmanager
        def _session(self, seconds, *, allow_file_requests):
            def send(method, params, **options):
                payloads.append((method, params))
                return dict(RESULT, model=params.get("model"))
            yield {"sessionId": "s-1"}, send

        def _select_requested_model(self, session, request, requested):
            pass

    cls = plugin._native.client_class(RecordingACP, ContextVar("levels-hermes", default=None),
                                      sys.modules[PLUGIN_NAME + ".live_stream"])
    return cls(), payloads


class LevelsCase(unittest.TestCase):
    def setUp(self):
        self.providers = importlib.import_module("providers")
        self.profile = self.providers.get_provider_profile(SLUG)
        self.assertIs(type(self.profile), plugin.MistralACPProfile)
        self.discoveries = []
        saved = dict(plugin._DISCOVERED)
        plugin._DISCOVERED.clear()
        self.addCleanup(lambda: (plugin._DISCOVERED.clear(), plugin._DISCOVERED.update(saved)))
        self.home = HOME
        for patcher in (patch.object(plugin._native, "_pool_home", lambda: self.home),
                        patch.object(plugin, "_discover", lambda: self.discoveries.append(1))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.assertEqual(self.discoveries, [])

    def fill(self, rows=ROWS, home=HOME, when=None):
        plugin._DISCOVERED[home] = (time.monotonic() if when is None else when, rows)

    def assert_nothing_declared(self):
        for model in list(LEVELS) + [UNKNOWN]:
            self.assertIsNone(self.profile.supported_reasoning_efforts(model))
            self.assertIsNone(self.profile.setup_reasoning_efforts(model))
        self.assertEqual(self.profile.model_capabilities, {})


class SeamsTest(LevelsCase):
    def test_declared_after_discovery(self):
        normalize = importlib.import_module("agent.reasoning_effort")._normalize_declared_efforts
        self.fill()
        self.assertEqual(self.profile.model_capabilities,
                         {model: {"reasoning_efforts": list(levels)} for model, levels in LEVELS.items()})
        for model, levels in LEVELS.items():
            with self.subTest(model=model):
                self.assertEqual(self.profile.supported_reasoning_efforts(model), levels)
                self.assertEqual(self.profile.setup_reasoning_efforts(model), SETUP[model])
                self.assertEqual(plugin.declared_levels(model), levels)
                self.assertEqual(normalize(self.profile.model_capabilities[model]["reasoning_efforts"]), levels)
                self.assertEqual(normalize(self.profile.supported_reasoning_efforts(model)), levels)
        for model in (UNKNOWN, None, 1, ["mistral-5-0-flash"], b"mistral-5-0-flash", ""):
            with self.subTest(model=repr(model)):
                self.assertIsNone(self.profile.supported_reasoning_efforts(model))
                self.assertIsNone(self.profile.setup_reasoning_efforts(model))
        self.assertNotIn(UNKNOWN, self.profile.model_capabilities)

    def test_registration(self):
        base = importlib.import_module("providers.base").ProviderProfile
        self.assertIs(self.profile.setup_reasoning_efforts, plugin.setup_levels)
        self.assertIsNot(plugin.MistralACPProfile.supported_reasoning_efforts, base.supported_reasoning_efforts)
        self.assertIs(type(plugin.MistralACPProfile.__dict__["model_capabilities"]), property)

    def test_off_only_model(self):
        self.fill(({"id": "m-off", "label": "m-off", "levels": ("none",)},))
        self.assertEqual(self.profile.supported_reasoning_efforts("m-off"), ("none",))
        self.assertEqual(self.profile.setup_reasoning_efforts("m-off"), ())
        self.assertEqual(self.profile.model_capabilities, {"m-off": {"reasoning_efforts": ["none"]}})

    def test_nothing_declared_without_known_levels(self):
        cases = [
            ("no entry", lambda: None),
            ("None result", lambda: self.fill(None)),
            ("empty rows", lambda: self.fill(())),
            ("rows without levels", lambda: self.fill(tuple({"id": r["id"], "label": r["label"]} for r in ROWS))),
            ("levels None", lambda: self.fill(tuple(dict(r, levels=None) for r in ROWS))),
            ("levels empty", lambda: self.fill(tuple(dict(r, levels=()) for r in ROWS))),
            ("levels list", lambda: self.fill(tuple(dict(r, levels=list(r["levels"])) for r in ROWS))),
            ("another home only", lambda: self.fill(home="other-home")),
        ]
        self.assertEqual(len(cases), 8)
        for name, prepare in cases:
            with self.subTest(case=name):
                plugin._DISCOVERED.clear()
                prepare()
                self.assert_nothing_declared()

    def test_nothing_declared_outside_the_launch_home(self):
        self.fill()
        self.home = None
        self.assert_nothing_declared()

        def raising():
            raise RuntimeError("KEYMARK-scope")

        with patch.object(plugin._native, "_pool_home", raising):
            self.assert_nothing_declared()

    def test_old_entry_still_declares_until_invalidated(self):
        self.fill(when=0.0)
        self.assertEqual(self.profile.supported_reasoning_efforts("mistral-5-0-flash"), ("low", "high", "max"))
        self.profile.invalidate_catalog_cache()
        self.assert_nothing_declared()

    def test_new_objects_on_every_read(self):
        self.fill()
        first = self.profile.model_capabilities
        first["mistral-5-0-flash"]["reasoning_efforts"].append("xhigh")
        first["extra"] = {"reasoning_efforts": ["low"]}
        second = self.profile.model_capabilities
        self.assertIsNot(first, second)
        self.assertEqual(second["mistral-5-0-flash"], {"reasoning_efforts": ["low", "high", "max"]})
        self.assertNotIn("extra", second)
        self.assertEqual(plugin._DISCOVERED[HOME][1], ROWS)

    def test_assigned_value_is_not_kept(self):
        other = plugin.MistralACPProfile(name="mistral-acp-levels-under-test",
                                         model_capabilities={"m": {"reasoning_efforts": ["low"]}})
        self.assertEqual(other.model_capabilities, {})
        other.model_capabilities = {"m": {"reasoning_efforts": ["low"]}}
        self.assertEqual(other.model_capabilities, {})
        self.fill()
        copied = dataclasses.replace(self.profile)
        self.assertIs(type(copied), plugin.MistralACPProfile)
        self.assertEqual(copied.model_capabilities, self.profile.model_capabilities)

    def test_never_waits_for_a_discovery(self):
        self.fill()
        held, release = threading.Event(), threading.Event()

        def hold():
            with plugin._DISCOVERY_LOCK:
                held.set()
                release.wait(10)

        thread = threading.Thread(target=hold)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(release.set)
        self.assertTrue(held.wait(5))
        started = time.monotonic()
        self.assertEqual(self.profile.supported_reasoning_efforts("mistral-large-4-0"), LEVELS["mistral-large-4-0"])
        self.assertEqual(self.profile.setup_reasoning_efforts("mistral-large-4-0"), SETUP["mistral-large-4-0"])
        self.assertEqual(len(self.profile.model_capabilities), 7)
        self.assertLess(time.monotonic() - started, 1.0)


class Hermes107Test(LevelsCase):
    """What Hermes v1.0.7 does with the declarations."""

    def test_hermes_model_offers_the_levels(self):
        efforts = importlib.import_module("hermes_cli.main_provider_setup")._main_model_reasoning_efforts
        for model in list(LEVELS) + [UNKNOWN]:
            with self.subTest(model=model, memo="empty"):
                self.assertEqual(efforts(model, SLUG), FULL_SETUP)
        self.fill()
        for model in LEVELS:
            with self.subTest(model=model):
                self.assertEqual(efforts(model, SLUG), list(SETUP[model]))
        self.assertEqual(efforts(UNKNOWN, SLUG), FULL_SETUP)

    def test_menus_offer_every_level(self):
        offered = importlib.import_module("agent.reasoning_effort").offered_effort_levels
        inventory = importlib.import_module("hermes_cli.inventory")
        self.fill()
        for model in list(LEVELS) + [UNKNOWN]:
            with self.subTest(model=model):
                self.assertEqual(offered(SLUG, model, BASE_URL, "chat_completions"), FULL_MENU)
                rows = [{"slug": SLUG, "models": [model], "api_url": BASE_URL}]
                inventory._apply_capabilities(rows, metadata_config={})
                self.assertEqual(rows[0]["capabilities"][model], {"fast": False, "reasoning": True})

    def test_turns_send_the_same(self):
        resolve = importlib.import_module("hermes_constants").resolve_reasoning_config
        build_api_kwargs = importlib.import_module("agent.chat_completion_helpers").build_api_kwargs
        AIAgent = importlib.import_module("run_agent").AIAgent
        calls = []
        hook = plugin.MistralACPProfile.supported_reasoning_efforts

        def counting_hook(profile, model):
            calls.append(("hook", model))
            return hook(profile, model)

        def counting_setup(model):
            calls.append(("setup", model))
            return plugin.setup_levels(model)

        patchers = (patch.object(plugin.MistralACPProfile, "supported_reasoning_efforts", counting_hook),
                    patch.object(self.profile, "setup_reasoning_efforts", counting_setup))
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.assertEqual(len(SETTINGS), 10)

        def turns():
            seen = {}
            for model in list(LEVELS) + [UNKNOWN]:
                for value, expected in SETTINGS.items():
                    config = resolve({"agent": {"reasoning_effort": value}}, model)
                    agent = AIAgent(model=model, provider=SLUG, base_url=BASE_URL, api_key="",
                                    api_mode="chat_completions", quiet_mode=True, skip_memory=True,
                                    skip_background_review=True, skip_context_files=True, save_trajectories=False,
                                    session_id="levels-hermes", platform="cli", enabled_toolsets=[],
                                    reasoning_config=config)
                    kwargs = build_api_kwargs(agent, [{"role": "user", "content": "hi"}])
                    client, payloads = recording_client()
                    client._create_chat_completion(**kwargs)
                    self.assertEqual(len(payloads), 1)
                    method, payload = payloads[0]
                    payload = {key: item for key, item in payload.items() if key != "timeouts"}
                    self.assertEqual(method, "_hermes/v1/complete")
                    self.assertEqual(payload.get("reasoning"), expected)
                    self.assertEqual(kwargs.get("reasoning_effort"), expected)
                    seen[(model, value)] = (kwargs, payload)
            return seen

        before = turns()
        self.assertEqual(calls, [])
        self.fill()
        self.assertEqual(self.profile.supported_reasoning_efforts("mistral-5-0-flash"), LEVELS["mistral-5-0-flash"])
        calls.clear()
        after = turns()
        self.assertEqual(len(before), 80)
        self.assertEqual(after, before)
        self.assertEqual(calls, [])

    def test_declaration_as_model_information(self):
        models_dev = importlib.import_module("agent.models_dev")
        metadata = importlib.import_module("agent.model_metadata")
        routing = importlib.import_module("agent.image_routing")
        for model in list(LEVELS) + [UNKNOWN]:
            with self.subTest(model=model, memo="empty"):
                self.assertIsNone(models_dev.get_model_capabilities(SLUG, model))
        self.fill()
        for model in LEVELS:
            with self.subTest(model=model):
                caps = models_dev.get_model_capabilities(SLUG, model)
                self.assertEqual(caps.context_window, 200000)
                self.assertIs(caps.supports_tools, True)
                self.assertIsNone(caps.supports_reasoning)
                self.assertIsNone(caps.supports_vision)
                self.assertEqual(metadata.get_model_context_length(model, base_url=BASE_URL, provider=SLUG),
                                 CONTEXT[model])
                self.assertEqual(routing.decide_image_input_mode(SLUG, model, {}), "text")
        self.assertIsNone(models_dev.get_model_capabilities(SLUG, UNKNOWN))


if __name__ == "__main__":
    unittest.main()
