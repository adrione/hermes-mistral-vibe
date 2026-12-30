"""Test T6 (brief C6): the plugin's manifest, `plugin.yaml`, byte for byte, and what Hermes Agent v1.0.7 reads from it,
under Hermes' runtime Python: the fields its plugin listing shows, and the `requires_hermes` floor that
`hermes plugins install` checks before it installs anything (pm/plugin_declarations.py, manifest_version_error, which
calls hermes_cli/plugins_manifest.py, requires_hermes_error). Measured on Hermes 1.0.7: it checks that floor when it
installs the plugin, not when it loads an installed copy. The running version is patched: these tests never depend
on how this Hermes checkout names its own version.
"""
import unittest
from pathlib import Path
from unittest.mock import patch

from hermes_cli import plugins_manifest
from pm import plugin_declarations

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = (
    "name: mistral-acp\n"
    "kind: model-provider\n"
    'version: "2.3.1"\n'
    "description: Mistral Vibe 3.2.7, 3.2.8 and 3.2.9 ACP model provider with streaming and Hermes-owned tool calls.\n"
    "author: Thorballer\n"
    'requires_hermes: ">=1.0.7"\n'
)


class PluginManifestTest(unittest.TestCase):
    def manifest(self):
        parsed = plugins_manifest.parse_manifest_file(ROOT / "plugin.yaml", ROOT, "user", "")
        self.assertIsNotNone(parsed)
        return parsed

    def test_manifest_text(self):
        self.assertEqual((ROOT / "plugin.yaml").read_bytes(), MANIFEST.encode("utf-8"))

    def test_fields_hermes_reads(self):
        parsed = self.manifest()
        self.assertEqual(parsed.name, "mistral-acp")
        self.assertEqual(parsed.version, "2.3.1")
        self.assertEqual(parsed.description,
                         "Mistral Vibe 3.2.7, 3.2.8 and 3.2.9 ACP model provider with streaming and "
                         "Hermes-owned tool calls.")
        self.assertEqual(parsed.author, "Thorballer")
        self.assertEqual(parsed.requires_hermes, ">=1.0.7")
        self.assertEqual(plugins_manifest.package_manifest_version(ROOT), "2.3.1")

    def test_requires_hermes_floor(self):
        parsed = self.manifest()
        raw = plugin_declarations.read_native_manifest(ROOT / "plugin.yaml")
        for running in ("1.0.7", "1.0.8", "1.1.0", "2.0.0"):
            with self.subTest(running=running), \
                    patch.object(plugins_manifest, "running_hermes_version", return_value=running):
                self.assertIsNone(plugins_manifest.requires_hermes_error(parsed))
                self.assertIsNone(plugin_declarations.manifest_version_error(raw, "mistral-acp"))
        for running in ("1.0.6", "1.0.0", "0.23.4"):
            with self.subTest(running=running), \
                    patch.object(plugins_manifest, "running_hermes_version", return_value=running):
                self.assertEqual(plugins_manifest.requires_hermes_error(parsed),
                                 f"requires hermes >=1.0.7, running {running}")
                self.assertEqual(plugin_declarations.manifest_version_error(raw, "mistral-acp"),
                                 f"Plugin 'mistral-acp' requires hermes >=1.0.7, running {running}")


if __name__ == "__main__":
    unittest.main()
