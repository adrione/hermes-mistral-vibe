"""README: the section that says this repository is a fork, and the install line that installs this fork."""
import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent

ABOUT = (
    "## About this fork\n"
    "\n"
    "This is an unofficial community fork of [Thorballer/hermes-mistral-acp](https://github.com/Thorballer/hermes-mistral-acp). It is not affiliated with or endorsed by Mistral AI or Nous Research. The upstream history, its MIT license and its copyright notice are kept; the commits on top of upstream `9afaa3e` are this fork's changes. The plugin's internal name is still `mistral-acp`, so it installs into the same folder as the upstream plugin.\n"
    "\n"
    "To install this fork, follow Install below. `hermes plugins install Thorballer/hermes-mistral-acp` installs the upstream plugin instead, which needs Mistral Vibe 2.24.5.\n"
    "\n"
    "What the fork changes:\n"
    "\n"
    "- Runs on Mistral Vibe 3.2.7, 3.2.8 or 3.2.9 through Vibe's unified runtime. Vibe 2.24.5, which upstream pins, is no longer supported.\n"
    "- Lists the models the signed-in Vibe offers and refuses any other model before calling Mistral. Hermes gets the context window of seven known models.\n"
    "- Passes the HTTP status of a Mistral failure to Hermes, so that Hermes can classify it (`auth`, `billing`, `rate_limit`, `server_error` and others) and choose how to recover, also when Mistral reports the failure inside a reply that had already started streaming.\n"
    "- Applies a temperature Hermes sends, from 0 to 1.5, except to models that pick their own sampling, such as `mistral-large-4-0`; Vibe 3.2.8 and 3.2.9 also count `mistral-5-0-flash` and `mistral-5-0-nano` among them and then send them no temperature at all. Hermes Agent 1.0.7 sends one for some of its auxiliary tasks, not for the conversation itself.\n"
    "- Applies the reasoning effort set in Hermes (`/reasoning`, or `agent.reasoning_effort`), on the levels each model offers (thinking off gives the lowest level of a model that cannot turn reasoning off); without one, Vibe's default (`high`) applies.\n"
    "- Declares to Hermes the reasoning levels Vibe announces for each model (see Install). Hermes Agent 1.0.7 offers them in `hermes model`; its `/reasoning` command and the app still offer every level.\n"
    "- Bounds each call by the time windows listed under Timeouts, and reports a timeout to Hermes when one of these windows expired, not when one of Vibe's own stall limits ends a reply.\n"
    "- Makes `--hermes-native` a real switch between native and stock modes, based on Thorballer/hermes-mistral-acp#2 by kyoto-aircon.\n"
    "- Starts Vibe with an allowlist of environment variables, so that other providers' keys and Hermes' own variables do not reach it, and adds `./vibe-acp-local --doctor`, `./vibe-acp-local --sign-in` (which can use a device code on a machine without a screen) and `./vibe-acp-local --sign-out`.\n"
    "- Looks for the plugin's Vibe in a folder of the plugin's own, `~/.local/share/hermes-mistral-acp/tools`, never among uv tools, and gives that Vibe a sign-in folder of the plugin's own, `~/.local/share/hermes-mistral-acp/vibe-home`, as its `VIBE_HOME`, which the launcher sets for that Vibe alone; `MISTRAL_ACP_VIBE_TOOL_DIR` and `MISTRAL_ACP_VIBE_HOME` name other folders, and an install that set `VIBE_HOME` keeps it. When that Vibe is missing or cannot start, Hermes shows one message that names `vibe-acp-local --doctor` and does not retry. `--sign-in` uses Vibe's device code unless `VIBE_CLI_OIDC_FLOW` says otherwise. When Vibe is not signed in, Hermes' message names `vibe-acp-local --sign-in`.\n"
    "- Keeps one cache affinity per Hermes conversation, closes each Vibe session at the end of its turn, replaces a warm process after 500 turns, and logs one usage line per successful model call.\n"
    "- Adds contract tests that run the real Vibe 3.2.7, 3.2.8 and 3.2.9 wheels against a local fake Mistral server, and a GitHub Actions workflow.\n"
    "\n"
    "Status and known limits:\n"
    "\n"
    "- Tested on macOS with Hermes Agent 1.0.7 and Mistral Vibe 3.2.7. The automated tests, which run against a local fake Mistral server, have passed on macOS and, in the GitHub Actions workflow, on Ubuntu. A real turn against Mistral was tried on macOS alone. Vibe 3.2.8 and 3.2.9 were tested against the local fake Mistral server on macOS, not with a Mistral account. Not tested on Windows.\n"
    "- Stock mode (without `--hermes-native`) is not validated on Vibe 3.2.7, 3.2.8 or 3.2.9.\n"
    "- Image inputs: a base64 data URL (PNG, JPEG, WebP or GIF, at most 10 MiB of base64 data per image) in an `image_url` part of a user message or a tool result is sent to Mistral, at its place in the message; Vibe keeps the 8 most recent images of a request. Links and file paths are never opened. An image that is not sent leaves a text note that says why. Vibe does not announce which models take images, so the plugin declares no vision support, and by default Hermes describes an attached image with its own vision tool first. To send images to the model itself, set `supports_vision: true` in Hermes' `config.yaml`, under `model` or, for one model, under its name in `providers.mistral-acp.models`; `agent.image_input_mode: native` alone is not enough (measured with Hermes 1.1.1: the image is still replaced by a description). When Mistral answers HTTP 400 \"Image input is not enabled for this model\", that call is sent once more with a text note in place of each image. Measured with the local fake Mistral server.\n"
    "- Billing on a Mistral Vibe subscription is not guaranteed: see Billing below.\n"
    "- A network failure that lasts a whole turn can lead to 18 calls, measured with Hermes Agent 1.0.7 (see Errors below).\n"
    "\n"
    "How it was made: Hermes Agent ran the work and wrote the briefs and the prompts. Mistral Vibe (model Mistral 5 Flash) wrote the code and the tests into the repository; most prompts gave it the exact text to write. Every change was checked by the tests and reviewed adversarially by OpenAI Codex before it was committed: the 13 reviews that made the changes above took 19 Codex passes and found 7 issues, all fixed. After them the plugin had 354 tests; upstream had 28. The plugin was also tried for real through Hermes Agent 1.0.7 on a Mistral Vibe subscription. Docstrings and comments refer to review rounds (such as r11) and to criteria of review briefs (such as N7) that are not published.\n"
)
TAGLINE_START = "A community model provider that uses the local Mistral Vibe CLI over Agent Client Protocol (ACP)."
REQUIRES = ("Requires Hermes Agent (tested with **1.0.7**) and **Mistral Vibe 3.2.7**, **3.2.8** or **3.2.9**, "
            "the only Vibe versions validated with this plugin; Vibe 2.24.5 is no longer supported. The release was tested on "
            "macOS. Install one of these exact versions and sign in to Vibe first. The block below installs 3.2.7, "
            "the version tried with a Mistral account; to install 3.2.8 or 3.2.9 instead, write "
            "`requirements-vibe-3.2.8.txt` or `requirements-vibe-3.2.9.txt` in place of "
            "`requirements-vibe.txt` in its last line:")
INSTALL_LINE = "hermes plugins install adrione/hermes-mistral-vibe --enable"
UPSTREAM_SENTENCE = ("`hermes plugins install Thorballer/hermes-mistral-acp` installs the upstream plugin instead, "
                     "which needs Mistral Vibe 2.24.5.")
HEADINGS = [
    "## About this fork",
    "## Install",
    "## Diagnose",
    "## Machine without a screen",
    "## Sign out",
    "## Security, privacy and compatibility",
    "## Billing and the `--hermes-native` fallback",
    "## Timeouts",
    "## Errors",
    "## Development",
]
SESSION_FOLDERS = ("- Vibe 3.2.7 keeps a small folder for every turn under `logs/session/plugins/data/` in its "
                   "`VIBE_HOME` (a few kilobytes each) and does not remove it. You can delete that `data` folder "
                   "while Hermes is stopped.")

# The ten README sentences that first named Vibe 3.2.8, as (before, after) pairs: with the later edits below undone,
# each `after` occurs once, and undoing the ten gives back the README they started from, whose sha256 is
# README_BEFORE_SHA256.
README_EDITS = [
    ("- Runs on Mistral Vibe 3.2.7 through Vibe's unified runtime.",
     "- Runs on Mistral Vibe 3.2.7 or 3.2.8 through Vibe's unified runtime."),
    ("except to models that pick their own sampling, such as `mistral-large-4-0`. Hermes Agent 1.0.7 sends one",
     "except to models that pick their own sampling, such as `mistral-large-4-0`; Vibe 3.2.8 also counts "
     "`mistral-5-0-flash` and `mistral-5-0-nano` among them and then sends them no temperature at all. Hermes "
     "Agent 1.0.7 sends one"),
    ("- Adds contract tests that run the real Vibe 3.2.7 wheel against a local fake Mistral server",
     "- Adds contract tests that run the real Vibe 3.2.7 and 3.2.8 wheels against a local fake Mistral server"),
    ("A real turn against Mistral was tried on macOS alone. ",
     "A real turn against Mistral was tried on macOS alone. Vibe 3.2.8 was tested against the local fake "
     "Mistral server on macOS, not with a Mistral account. "),
    ("- Stock mode (without `--hermes-native`) is not validated on Vibe 3.2.7.",
     "- Stock mode (without `--hermes-native`) is not validated on Vibe 3.2.7 or 3.2.8."),
    ("and **Mistral Vibe 3.2.7**, the only Vibe version validated with this plugin; Vibe 2.24.5 is no longer "
     "supported. The release was tested on macOS. Install that exact version and sign in to Vibe first:",
     "and **Mistral Vibe 3.2.7** or **3.2.8**, the only Vibe versions validated with this plugin; Vibe 2.24.5 "
     "is no longer supported. The release was tested on macOS. Install one of these exact versions and sign in "
     "to Vibe first. The block below installs 3.2.7, the version tried with a Mistral account; to install 3.2.8 "
     "instead, write `requirements-vibe-3.2.8.txt` in place of `requirements-vibe.txt` in its last line:"),
    ("Vibe offers to update itself, and an update replaces 3.2.7: the plugin then refuses to start.",
     "Vibe offers to update itself, and an update replaces the version you installed: the plugin refuses to "
     "start on any version but 3.2.7 and 3.2.8."),
    ("`tests_contract/` starts the real launcher on Vibe 3.2.7 against a local fake Mistral server",
     "`tests_contract/` starts the real launcher on the Vibe, 3.2.7 or 3.2.8, of the Python that runs them, "
     "against a local fake Mistral server"),
    ("runs these commands on Ubuntu and macOS for every push and pull request, with the hashed Vibe 3.2.7 wheel "
     "and Hermes v1.0.7 at a pinned commit.",
     "runs these commands for every push and pull request, with Hermes v1.0.7 at a pinned commit: on Ubuntu and "
     "macOS with the hashed Vibe 3.2.7 wheel (`ci/requirements-vibe.txt`), and on Ubuntu with the hashed Vibe "
     "3.2.8 wheel (`ci/requirements-vibe-3.2.8.txt`)."),
    ("and the `vibe-version` line says `FAIL` for any Vibe but 3.2.7.",
     "and the `vibe-version` line says `FAIL` for any Vibe but 3.2.7 and 3.2.8."),
]
README_BEFORE_SHA256 = "75794d0267cd9e68e77580644f97a2032e415de7c9f056305899d2c9cc6dadaa"
# The sentence on where the workflow runs, as a (before, after) pair: undoing it gives back the README of the
# Vibe-versions change, whose sha256 is README_CI_BEFORE_SHA256.
README_CI_EDITS = [
    ("The GitHub Actions workflow `.github/workflows/ci.yml` runs these commands for every push and pull request, "
     "with Hermes v1.0.7 at a pinned commit: on Ubuntu and macOS with the hashed Vibe 3.2.7 wheel "
     "(`ci/requirements-vibe.txt`), and on Ubuntu with the hashed Vibe 3.2.8 wheel (`ci/requirements-vibe-3.2.8.txt`).",
     "The GitHub Actions workflow `.github/workflows/ci.yml` runs these commands on Ubuntu for every push and pull "
     "request, with Hermes v1.0.7 at a pinned commit, once with the hashed Vibe 3.2.7 wheel "
     "(`ci/requirements-vibe.txt`) and once with the hashed Vibe 3.2.8 wheel (`ci/requirements-vibe-3.2.8.txt`); on "
     "macOS, the tests are run outside the workflow."),
]
README_CI_BEFORE_SHA256 = "263fde49e97dcf388b07c1ad07342540e3d76f92b6d0e379bb8cdb4b73bdc0dc"
# The eleven README texts that name Vibe 3.2.9 beside 3.2.7 and 3.2.8, as (before, after) pairs: undoing them
# gives back the README of the sentence above, whose sha256 is README_VIBE_329_BEFORE_SHA256.
README_VIBE_329_EDITS = [
    ("- Runs on Mistral Vibe 3.2.7 or 3.2.8 through Vibe's unified runtime.",
     "- Runs on Mistral Vibe 3.2.7, 3.2.8 or 3.2.9 through Vibe's unified runtime."),
    ("; Vibe 3.2.8 also counts `mistral-5-0-flash` and `mistral-5-0-nano` among them and then sends them "
     "no temperature at all.",
     "; Vibe 3.2.8 and 3.2.9 also count `mistral-5-0-flash` and `mistral-5-0-nano` among them and then "
     "send them no temperature at all."),
    ("- Adds contract tests that run the real Vibe 3.2.7 and 3.2.8 wheels against a local fake Mistral "
     "server",
     "- Adds contract tests that run the real Vibe 3.2.7, 3.2.8 and 3.2.9 wheels against a local fake "
     "Mistral server"),
    ("Vibe 3.2.8 was tested against the local fake Mistral server on macOS, not with a Mistral account.",
     "Vibe 3.2.8 and 3.2.9 were tested against the local fake Mistral server on macOS, not with a Mistral "
     "account."),
    ("- Stock mode (without `--hermes-native`) is not validated on Vibe 3.2.7 or 3.2.8.",
     "- Stock mode (without `--hermes-native`) is not validated on Vibe 3.2.7, 3.2.8 or 3.2.9."),
    ("and **Mistral Vibe 3.2.7** or **3.2.8**, the only Vibe versions validated with this plugin;",
     "and **Mistral Vibe 3.2.7**, **3.2.8** or **3.2.9**, the only Vibe versions validated with this "
     "plugin;"),
    ("to install 3.2.8 instead, write `requirements-vibe-3.2.8.txt` in place of `requirements-vibe.txt` in "
     "its last line:",
     "to install 3.2.8 or 3.2.9 instead, write `requirements-vibe-3.2.8.txt` or "
     "`requirements-vibe-3.2.9.txt` in place of `requirements-vibe.txt` in its last line:"),
    ("the plugin refuses to start on any version but 3.2.7 and 3.2.8.",
     "the plugin refuses to start on any version but 3.2.7, 3.2.8 and 3.2.9."),
    ("starts the real launcher on the Vibe, 3.2.7 or 3.2.8, of the Python that runs them,",
     "starts the real launcher on the Vibe, 3.2.7, 3.2.8 or 3.2.9, of the Python that runs them,"),
    ("once with the hashed Vibe 3.2.7 wheel (`ci/requirements-vibe.txt`) and once with the hashed Vibe "
     "3.2.8 wheel (`ci/requirements-vibe-3.2.8.txt`); on macOS,",
     "once with the hashed Vibe 3.2.7 wheel (`ci/requirements-vibe.txt`), once with the hashed Vibe 3.2.8 "
     "wheel (`ci/requirements-vibe-3.2.8.txt`) and once with the hashed Vibe 3.2.9 wheel "
     "(`ci/requirements-vibe-3.2.9.txt`); on macOS,"),
    ("and the `vibe-version` line says `FAIL` for any Vibe but 3.2.7 and 3.2.8.",
     "and the `vibe-version` line says `FAIL` for any Vibe but 3.2.7, 3.2.8 and 3.2.9."),
]
README_VIBE_329_BEFORE_SHA256 = "d2976d43dce682145e1499af336fc31f2f99a805275353881213a80b2e15ec76"
# Image inputs: the limit bullet and the sentence in "Security, privacy and compatibility"; undone before the
# older pinned hashes are compared.
README_IMAGE_EDITS = [
    ("- Image inputs are not supported.\n",
     "- Image inputs: a base64 data URL (PNG, JPEG, WebP or GIF, at most 10 MiB of base64 data per image) in an `image_url` part of a user message or a tool result is sent to Mistral, at its place in the message; Vibe keeps the 8 most recent images of a request. Links and file paths are never opened. An image that is not sent leaves a text note that says why. Vibe does not announce which models take images, so the plugin declares no vision support, and by default Hermes describes an attached image with its own vision tool first. To send images to the model itself, set `supports_vision: true` in Hermes' `config.yaml`, under `model` or, for one model, under its name in `providers.mistral-acp.models`; `agent.image_input_mode: native` alone is not enough (measured with Hermes 1.1.1: the image is still replaced by a description). When Mistral answers HTTP 400 \"Image input is not enabled for this model\", that call is sent once more with a text note in place of each image. Measured with the local fake Mistral server.\n"),
    ("Text and function calls are supported; image inputs are not.",
     "Text, function calls and data-URL image inputs are supported."),
]


def undo(text, edits):
    """`text` with the (before, after) pairs of `edits` undone, the last pair first."""
    for old, new in reversed(edits):
        text = text.replace(new, old)
    return text


class ReadmeForkTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.lines = self.text.split("\n")

    def section(self, heading):
        start = self.lines.index(heading)
        end = next(i for i in range(start + 1, len(self.lines)) if self.lines[i].startswith("## "))
        return "\n".join(self.lines[start:end])

    def test_about_section_text(self):
        self.assertEqual(self.section("## About this fork"), ABOUT)
        self.assertEqual(self.text.count(ABOUT), 1)

    def test_about_section_place(self):
        self.assertEqual(self.lines[0], "# Mistral Vibe ACP for Hermes Agent")
        self.assertEqual(self.lines[1], "")
        self.assertTrue(self.lines[2].startswith(TAGLINE_START))
        self.assertEqual(self.lines[3], "")
        self.assertEqual(self.lines[4], "## About this fork")
        self.assertEqual([line for line in self.lines if line.startswith("## ")], HEADINGS)
        self.assertEqual(self.lines.index("## Install"), 4 + len(ABOUT.split("\n")))

    def test_install_names_this_fork(self):
        install = self.section("## Install").split("\n")
        self.assertEqual(install[2], REQUIRES)
        self.assertEqual(self.lines.count(REQUIRES), 1)
        self.assertEqual(install[4:6], ["```sh", INSTALL_LINE])
        self.assertEqual(self.lines.count(INSTALL_LINE), 1)
        for gone in ("0.23.4", "or newer", "hermes plugins install Thorballer/hermes-mistral-acp --enable",
                     "<commit>", " --ref "):
            with self.subTest(gone=gone):
                self.assertEqual(self.text.count(gone), 0)
        self.assertEqual(self.text.count("hermes plugins install Thorballer/hermes-mistral-acp"), 1)
        self.assertEqual(self.text.count(UPSTREAM_SENTENCE), 1)
        self.assertIn(UPSTREAM_SENTENCE, self.section("## About this fork"))

    def test_about_section_words(self):
        about = self.section("## About this fork")
        words = about.lower().replace("-", " ").split()
        self.assertGreater(len(words), 0)
        for word in ("only", "first", "cost", "costs", "cheap", "cheaper", "save", "saves", "savings"):
            with self.subTest(word=word):
                self.assertNotIn(word, words)
        for text in ("\u2014", "\u2013", "/Users/", "<", "TODO"):
            with self.subTest(text=text):
                self.assertNotIn(text, about)
        self.assertTrue(about.isascii())

    def test_session_folders_bullet(self):
        section = self.section("## Security, privacy and compatibility").split("\n")
        bullets = [line for line in section if line.startswith("- ")]
        self.assertEqual(len(bullets), 5)
        self.assertEqual(bullets[-1], SESSION_FOLDERS)
        self.assertEqual(section[-2:], [SESSION_FOLDERS, ""])
        self.assertEqual(self.text.count(SESSION_FOLDERS), 1)

    def test_vibe_versions_edits(self):
        """The ten sentences on Vibe 3.2.7 and 3.2.8, each once, and nothing else of the README changed but the later
        edits, undone first: the texts that name Vibe 3.2.9 (README_VIBE_329_EDITS), then the sentence on where
        the workflow runs (README_CI_EDITS)."""
        self.assertEqual(len(README_EDITS), 10)
        before = undo(undo(self.text, README_IMAGE_EDITS), README_VIBE_329_EDITS)
        for old, new in README_CI_EDITS:
            before = before.replace(new, old)
        for old, new in reversed(README_EDITS):
            with self.subTest(sentence=new[:60]):
                self.assertEqual(before.count(new), 1)
            before = before.replace(new, old)
        self.assertEqual(hashlib.sha256(before.encode("utf-8")).hexdigest(), README_BEFORE_SHA256)


    def test_image_edits(self):
        """The two image sentences, each once, and the old ones gone."""
        self.assertEqual(len(README_IMAGE_EDITS), 2)
        for old, new in README_IMAGE_EDITS:
            with self.subTest(sentence=new[:60]):
                self.assertEqual(self.text.count(new), 1)
                self.assertEqual(self.text.count(old), 0)

    def test_ci_sentence_edit(self):
        """The sentence on where the workflow runs (on Ubuntu with the hashed Vibe wheels; on macOS, the tests run
        outside the workflow): with the texts that name Vibe 3.2.9 undone, once, in `## Development`, the old
        sentence gone, and nothing else of the README changed."""
        self.assertEqual(len(README_CI_EDITS), 1)
        old, new = README_CI_EDITS[0]
        text = undo(self.text, README_VIBE_329_EDITS)
        self.assertEqual(text.count(new), 1)
        self.assertEqual(text.count(old), 0)
        self.assertIn(new, text.split("\n## Development\n", 1)[1])
        self.assertNotIn("Ubuntu and macOS", self.text)
        before = undo(text.replace(new, old), README_IMAGE_EDITS)
        self.assertEqual(hashlib.sha256(before.encode("utf-8")).hexdigest(), README_CI_BEFORE_SHA256)

    def test_vibe_329_edits(self):
        """The eleven texts that name Vibe 3.2.9, each once, the ones they replace gone, and nothing else of the README
        changed."""
        self.assertEqual(len(README_VIBE_329_EDITS), 11)
        for old, new in README_VIBE_329_EDITS:
            with self.subTest(text=new[:60]):
                self.assertEqual(self.text.count(new), 1)
                self.assertEqual(self.text.count(old), 0)
        before = undo(undo(self.text, README_IMAGE_EDITS), README_VIBE_329_EDITS)
        self.assertEqual(hashlib.sha256(before.encode("utf-8")).hexdigest(), README_VIBE_329_BEFORE_SHA256)


if __name__ == "__main__":
    unittest.main()
