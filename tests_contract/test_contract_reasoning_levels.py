"""Contract tests of the reasoning levels the plugin declares: native_provider.offered_levels on the session/new answer
of the real Vibe 3.2.7 wheel, through the real launcher against the local fake (with and without a model catalog)."""
import copy
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

import fake_catalog
import fake_mistral
from test_contract_wire import VALIDATED_VIBE, VibeContractCase, installed_vibe

ROOT = Path(__file__).resolve().parent.parent
native = None


def setUpModule():
    global native
    spec = importlib.util.spec_from_file_location("mistral_acp_levels_contract_native", ROOT / "native_provider.py")
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)


REAL7_LEVELS = {
    "mistral-large-4-0": ("low", "medium", "high"),
    "mistral-5-0-flash": ("low", "high", "max"),
    "mistral-5-0-nano": ("low", "high", "max"),
    "mistral-medium-latest": ("none", "high"),
    "zai-glm-5-3": ("low", "high", "max"),
    "zai-glm-5-3-flash": ("low", "high", "max"),
    "deepseek-v4-1-flash-1017": ("none", "low", "high", "max"),
}
REAL7_IDS = list(REAL7_LEVELS)
# A copy of REAL7 in which Mistral's catalog gives no `reasoning` for mistral-5-0-flash and a level of the model's own
# for zai-glm-5-3 (Vibe keeps it as written, and the plugin declares nothing for it). For mistral-5-0-flash, Vibe 3.2.7
# then offers its default five (nothing declared); Vibe 3.2.8 and 3.2.9 know the Mistral 5 models and offer off,
# low, high and max, which the plugin declares with Vibe's off as Hermes' none. Per version: (offered, declared or None).
UNANNOUNCED_FLASH = {
    "3.2.7": (["off", "low", "medium", "high", "max"], None),
    "3.2.8": (["off", "low", "high", "max"], ("none", "low", "high", "max")),
    "3.2.9": (["off", "low", "high", "max"], ("none", "low", "high", "max")),
}
UNANNOUNCED = copy.deepcopy(fake_catalog.REAL7)
for _row in UNANNOUNCED:
    if _row["id"] == "mistral-5-0-flash":
        del _row["parameters"]["reasoning"]
    if _row["id"] == "zai-glm-5-3":
        _row["parameters"]["reasoning"] = ["low", "Turbo"]


class ContractLevelsTest(VibeContractCase):
    def start_with_catalog(self, catalog):
        def make(scenario, **kwargs):
            return fake_catalog.CatalogFake(scenario, catalog, **kwargs)
        with patch.object(fake_mistral, "FakeMistral", make):
            self.start("text")
        self.assertIs(type(self.fake), fake_catalog.CatalogFake)

    def session_new(self):
        answer, _ = self.call("initialize", {"protocolVersion": 1, "clientCapabilities": {},
                                             "clientInfo": {"name": "contract-test", "version": "0"}})
        self.assertIn("result", answer)
        answer, _ = self.call("session/new", {"cwd": str(self.cwd), "mcpServers": []})
        self.assertIsInstance((answer.get("result") or {}).get("sessionId"), str)
        return answer["result"]

    def thinking_levels(self, result):
        option = [item for item in result["configOptions"] if item.get("id") == "model"][0]
        return {item["value"]: item["_meta"]["thinking_levels"] for item in option["options"]}

    def test_levels_of_the_real_catalog(self):
        self.start_with_catalog(fake_catalog.REAL7)
        result = self.session_new()
        self.assertEqual(self.thinking_levels(result),
                         {row["id"]: ["off" if level == "none" else level for level in row["parameters"]["reasoning"]]
                          for row in fake_catalog.REAL7})
        self.assertEqual(native.offered_levels(result), REAL7_LEVELS)
        self.assertEqual([row["id"] for row in native.offered_models(result)], REAL7_IDS)

    def test_unannounced_levels_declare_nothing(self):
        self.assertEqual(tuple(UNANNOUNCED_FLASH), VALIDATED_VIBE)
        offered, declared = UNANNOUNCED_FLASH[installed_vibe(self)]
        self.start_with_catalog(UNANNOUNCED)
        result = self.session_new()
        sent = self.thinking_levels(result)
        self.assertEqual(sent["mistral-5-0-flash"], offered)
        self.assertEqual(sent["zai-glm-5-3"], ["low", "Turbo"])
        expected = {model: levels for model, levels in REAL7_LEVELS.items()
                    if model not in ("mistral-5-0-flash", "zai-glm-5-3")}
        if declared is not None:
            expected["mistral-5-0-flash"] = declared
        self.assertEqual(native.offered_levels(result), expected)
        self.assertEqual([row["id"] for row in native.offered_models(result)], REAL7_IDS)

    def test_no_catalog(self):
        self.start("text")
        result = self.session_new()
        self.assertEqual(self.thinking_levels(result), {"mistral-large-4-0": ["low", "medium", "high"]})
        self.assertEqual(native.offered_levels(result), {"mistral-large-4-0": ("low", "medium", "high")})


if __name__ == "__main__":
    unittest.main()
