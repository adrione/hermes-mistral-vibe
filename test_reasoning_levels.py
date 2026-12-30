"""Tests of the reasoning levels the plugin declares to Hermes: native_provider.offered_levels, and the
sentences of docs/reference.md on the levels, on the automated tests and on stock mode's tool calls. Standard library only: no Hermes,
no Vibe."""
import copy
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
native = None


def setUpModule():
    global native
    spec = importlib.util.spec_from_file_location("mistral_acp_levels_native", ROOT / "native_provider.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    native = module


REAL7_OPTIONS = [
    {"value": "mistral-large-4-0", "name": "Mistral Large 4", "description": "mistral-large-4-0",
     "_meta": {"thinking_levels": ["low", "medium", "high"]}},
    {"value": "mistral-5-0-flash", "name": "Mistral 5 Flash (Preview)", "description": "mistral-5-0-flash",
     "_meta": {"thinking_levels": ["low", "high", "max"]}},
    {"value": "mistral-5-0-nano", "name": "Mistral 5 Nano (Preview)", "description": "mistral-5-0-nano",
     "_meta": {"thinking_levels": ["low", "high", "max"]}},
    {"value": "mistral-medium-latest", "name": "Mistral Medium 3.5", "description": "mistral-medium-latest",
     "_meta": {"thinking_levels": ["off", "high"]}},
    {"value": "zai-glm-5-3", "name": "GLM 5.3 (Mistral Hosted)", "description": "zai-glm-5-3",
     "_meta": {"thinking_levels": ["low", "high", "max"]}},
    {"value": "zai-glm-5-3-flash", "name": "GLM 5.3 Flash (Mistral Hosted)", "description": "zai-glm-5-3-flash",
     "_meta": {"thinking_levels": ["low", "high", "max"]}},
    {"value": "deepseek-v4-1-flash-1017", "name": "DeepSeek V4.1 Flash (Mistral Hosted)",
     "description": "deepseek-v4-1-flash-1017", "_meta": {"thinking_levels": ["off", "low", "high", "max"]}},
]
REAL7_ROWS = [{"id": option["value"], "label": option["name"]} for option in REAL7_OPTIONS]
# The levels the plugin declares for the account's seven models, in Hermes' words (Vibe's `off` is `none`).
REAL7_LEVELS = {
    "mistral-large-4-0": ("low", "medium", "high"),
    "mistral-5-0-flash": ("low", "high", "max"),
    "mistral-5-0-nano": ("low", "high", "max"),
    "mistral-medium-latest": ("none", "high"),
    "zai-glm-5-3": ("low", "high", "max"),
    "zai-glm-5-3-flash": ("low", "high", "max"),
    "deepseek-v4-1-flash-1017": ("none", "low", "high", "max"),
}
# `_meta` values that leave a model's levels unknown: the model is still listed, and nothing is declared for it.
UNKNOWN_META = [
    ("no _meta", None),
    ("_meta None", {"_meta": None}),
    ("_meta list", {"_meta": [["low"]]}),
    ("_meta str", {"_meta": "low"}),
    ("no thinking_levels", {"_meta": {}}),
    ("thinking_levels None", {"_meta": {"thinking_levels": None}}),
    ("thinking_levels str", {"_meta": {"thinking_levels": "low"}}),
    ("thinking_levels dict", {"_meta": {"thinking_levels": {"low": 1}}}),
    ("thinking_levels tuple-like int", {"_meta": {"thinking_levels": 3}}),
    ("empty list", {"_meta": {"thinking_levels": []}}),
    ("default five", {"_meta": {"thinking_levels": ["off", "low", "medium", "high", "max"]}}),
    ("default five reordered", {"_meta": {"thinking_levels": ["max", "high", "medium", "low", "off"]}}),
    ("a model's own level", {"_meta": {"thinking_levels": ["low", "turbo"]}}),
    ("capitalised", {"_meta": {"thinking_levels": ["Low", "high"]}}),
    ("upper case", {"_meta": {"thinking_levels": ["LOW"]}}),
    ("minimal", {"_meta": {"thinking_levels": ["minimal", "high"]}}),
    ("Hermes' none", {"_meta": {"thinking_levels": ["none", "high"]}}),
    ("ultra", {"_meta": {"thinking_levels": ["high", "ultra"]}}),
    ("leading space", {"_meta": {"thinking_levels": [" low", "high"]}}),
    ("trailing space", {"_meta": {"thinking_levels": ["low", "high "]}}),
    ("empty str", {"_meta": {"thinking_levels": ["", "high"]}}),
    ("duplicate", {"_meta": {"thinking_levels": ["low", "low"]}}),
    ("int item", {"_meta": {"thinking_levels": ["low", 1]}}),
    ("None item", {"_meta": {"thinking_levels": ["low", None]}}),
    ("bool item", {"_meta": {"thinking_levels": [True]}}),
    ("list item", {"_meta": {"thinking_levels": [["low"]]}}),
    ("dict item", {"_meta": {"thinking_levels": [{"low": 1}]}}),
    ("seven items", {"_meta": {"thinking_levels": ["off", "low", "medium", "high", "xhigh", "max", "max"]}}),
    ("thinking_levels at the top", {"thinking_levels": ["low", "high"]}),
]
# Known levels, in any order: the declaration lists Hermes' words in Hermes' ladder order.
KNOWN_META = [
    (["max", "off", "low"], ("none", "low", "max")),
    (["xhigh", "high"], ("high", "xhigh")),
    (["off"], ("none",)),
    (["max"], ("max",)),
    (["off", "low", "medium", "high"], ("none", "low", "medium", "high")),
    (["low", "medium", "high", "max"], ("low", "medium", "high", "max")),
    (["off", "low", "medium", "high", "xhigh", "max"], ("none", "low", "medium", "high", "xhigh", "max")),
    (["high", "medium", "low"], ("low", "medium", "high")),
]

README_FORK_BULLET = (
    "- Declares to Hermes the reasoning levels Vibe announces for each model (see Install). Hermes Agent 1.0.7 offers "
    "them in `hermes model`; its `/reasoning` command and the app still offer every level.")
README_LEVELS = (
    "Vibe also announces the reasoning levels of each model it offers: on the account we tested, `low`, `high` and "
    "`max` for `mistral-5-0-flash`, `low`, `medium` and `high` for `mistral-large-4-0`, and `off` and `high` for "
    "`mistral-medium-latest`. The plugin declares these levels to Hermes for each model of the list, with Vibe's `off` "
    "as Hermes' `none`, in the three places Hermes reads them from a provider plugin: `reasoning_efforts` in the "
    "profile's per-model `model_capabilities`, its `supported_reasoning_efforts()` answer, and its "
    "`setup_reasoning_efforts`, which leaves `none` out. It declares nothing for a model whose levels Vibe does not "
    "announce, or announces only as its default set of five, and nothing until the plugin has listed the models in the "
    "running Hermes process, which can wait up to an hour after Hermes starts while Hermes uses its model cache; "
    "Hermes then offers every level for that model, as before. Hermes Agent 1.0.7 uses only `setup_reasoning_efforts`: "
    "after a model is picked, `hermes model` offers that model's levels and Disable reasoning. Its `/reasoning` "
    "command and the app's reasoning menu still offer every level. The declarations change nothing that the plugin "
    "sends to Vibe: for each level set in Hermes, it sends the same word as before, and Vibe applies the nearest level "
    "the model offers. Hermes 1.0.7 also takes a model's declaration as information on that model: it then reports its "
    "defaults for a model it has no data on, such as a 200,000-token context window, in its model information, while "
    "the context window it uses stays the one given above.")
README_STATUS = (
    "- Tested on macOS with Hermes Agent 1.0.7 and Mistral Vibe 3.2.7. The automated tests, which run against a local "
    "fake Mistral server, have passed on macOS and, in the GitHub Actions workflow, on Ubuntu. A real turn against "
    "Mistral was tried on macOS alone. Vibe 3.2.9 was also tried with a Mistral account, on macOS with Hermes Agent "
    "1.1.1; Vibe 3.2.8 was tested against the local fake Mistral server on macOS, not with a Mistral account. Not "
    "tested on Windows.")
README_STOCK = (
    "Vibe still offers its own tools to the model there, but its own approval policy refuses each of their calls "
    "without sending Hermes a permission request, so none of them runs, and the model may spend requests on them.")


def session(options):
    return {"sessionId": "s-1",
            "configOptions": [{"id": "model", "name": "Model", "currentValue": "mistral-large-4-0",
                               "category": "model", "type": "select", "options": options}]}


def entry(value, extra=None):
    option = {"value": value, "name": "N", "description": "d"}
    option.update(copy.deepcopy(extra or {}))
    return option


class Trap(dict):
    """An option entry that raises when read: nothing may read past the limit."""

    def get(self, *args, **kwargs):
        raise AssertionError("read after the limit")

    def __getitem__(self, *args, **kwargs):
        raise AssertionError("read after the limit")

    def __contains__(self, *args, **kwargs):
        raise AssertionError("read after the limit")


class OfferedLevelsTest(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(native.HERMES_LEVELS, {"off": "none", "low": "low", "medium": "medium", "high": "high",
                                                "xhigh": "xhigh", "max": "max"})
        self.assertEqual(list(native.HERMES_LEVELS), ["off", "low", "medium", "high", "xhigh", "max"])
        self.assertEqual(native.DEFAULT_LEVELS, frozenset({"off", "low", "medium", "high", "max"}))

    def test_real_answer(self):
        answer = session(copy.deepcopy(REAL7_OPTIONS))
        before = copy.deepcopy(answer)
        first = native.offered_levels(answer)
        second = native.offered_levels(answer)
        self.assertEqual(first, REAL7_LEVELS)
        self.assertEqual(list(first), [row["id"] for row in REAL7_ROWS])
        self.assertIs(type(first), dict)
        for levels in first.values():
            self.assertIs(type(levels), tuple)
        self.assertIsNot(first, second)
        self.assertEqual(answer, before)
        self.assertEqual(native.offered_models(answer), REAL7_ROWS)

    def test_known_levels_in_ladder_order(self):
        self.assertEqual(len(KNOWN_META), 8)
        for levels, expected in KNOWN_META:
            with self.subTest(levels=levels):
                answer = session([entry("m-1", {"_meta": {"thinking_levels": list(levels)}})])
                self.assertEqual(native.offered_levels(answer), {"m-1": expected})

    def test_unknown_levels_declare_nothing(self):
        self.assertEqual(len(UNKNOWN_META), 29)
        for name, extra in UNKNOWN_META:
            with self.subTest(case=name):
                answer = session([entry("m-1", extra), entry("m-2", {"_meta": {"thinking_levels": ["low", "max"]}})])
                self.assertEqual(native.offered_levels(answer), {"m-2": ("low", "max")})
                self.assertEqual([row["id"] for row in native.offered_models(answer)], ["m-1", "m-2"])

    def test_same_entries_as_offered_models(self):
        options = [
            1,
            entry("bad id", {"_meta": {"thinking_levels": ["low"]}}),
            entry("x" * 81, {"_meta": {"thinking_levels": ["low"]}}),
            entry("off-model", {"_meta": {"thinking_levels": ["max"]}, "disabled": True}),
            entry("m-1", {"_meta": {"thinking_levels": ["low", "high"]}}),
            entry("m-1", {"_meta": {"thinking_levels": ["max"]}}),
            entry("m-2", {"_meta": {"thinking_levels": ["turbo"]}}),
            entry("m-2", {"_meta": {"thinking_levels": ["high"]}}),
            entry("m-3", {"_meta": {"thinking_levels": ["off", "high"]}}),
        ]

        def disabled(option):
            return bool(option.get("disabled"))

        answer = session(options)
        self.assertEqual([row["id"] for row in native.offered_models(answer, disabled)], ["m-1", "m-2", "m-3"])
        self.assertEqual(native.offered_levels(answer, disabled), {"m-1": ("low", "high"), "m-3": ("none", "high")})
        self.assertEqual(native.offered_levels(answer)["off-model"], ("max",))
        self.assertNotIn("bad id", native.offered_levels(answer))

    def test_only_the_model_option(self):
        thinking = {"id": "thinking", "category": "thought_level", "currentValue": "high",
                    "options": [{"value": "low", "_meta": {"thinking_levels": ["low"]}}]}
        answer = {"sessionId": "s-1", "configOptions": [thinking, session([entry("m-1", {"_meta": {
            "thinking_levels": ["low"]}})])["configOptions"][0],
            {"id": "model", "options": [entry("m-9", {"_meta": {"thinking_levels": ["max"]}})]}]}
        self.assertEqual(native.offered_levels(answer), {"m-1": ("low",)})

    def test_limit(self):
        self.assertEqual(native.OFFERED_LIMIT, 32)
        options = ([entry(f"m{i:02d}", {"_meta": {"thinking_levels": ["low", "max"]}}) for i in range(32)]
                   + [Trap() for _ in range(3)])
        expected = {f"m{i:02d}": ("low", "max") for i in range(32)}

        def disabled_trap(option):
            if isinstance(option, Trap):
                raise AssertionError("disabled after the limit")
            return False

        self.assertEqual(native.offered_levels(session(options)), expected)
        self.assertEqual(native.offered_levels(session(options), disabled_trap), expected)

    def test_never_raises(self):
        cases = [None, 1, "x", [], {}, {"configOptions": None}, {"configOptions": [1, None, "model"]},
                 {"configOptions": [{"id": "model"}]}, {"configOptions": [{"id": "model", "options": None}]},
                 {"configOptions": [{"id": "model", "options": "abc"}]},
                 {"configOptions": [{"id": "model", "options": [None, 1, "x", [], {"value": None}]}]}]
        self.assertEqual(len(cases), 11)
        for index, case in enumerate(cases):
            with self.subTest(index=index):
                self.assertEqual(native.offered_levels(case), {})


class ReadmeLevelsTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
        self.lines = self.text.split("\n")

    def test_fork_bullet(self):
        self.assertEqual(self.text.count(README_FORK_BULLET), 1)
        index = self.lines.index(README_FORK_BULLET)
        self.assertTrue(self.lines[index - 1].startswith("- Applies the reasoning effort set in Hermes"))

    def test_levels_paragraph(self):
        self.assertEqual(self.text.count(README_LEVELS), 1)
        index = self.lines.index(README_LEVELS)
        self.assertTrue(self.lines[index - 4].startswith("Hermes uses a context window for the seven models"))
        self.assertEqual(self.lines[index - 3:index], ["", "### Reasoning levels", ""])
        self.assertEqual(self.lines[index + 1], "")
        self.assertEqual(self.lines[index + 2], "## Images")

    def test_status_bullet(self):
        self.assertEqual(self.text.count(README_STATUS), 1)
        self.assertIn(README_STATUS, self.lines)
        self.assertNotIn("has not run yet", self.text)
        self.assertNotIn("Not tested on Linux", self.text)

    def test_stock_mode_sentence(self):
        self.assertEqual(self.text.count(README_STOCK), 1)
        self.assertNotIn("Hermes refuses each permission request", self.text)


if __name__ == "__main__":
    unittest.main()
