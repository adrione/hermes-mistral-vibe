"""docs/reference.md: the section that says this repository is a fork, the install line that installs this fork, the section on
images, and the proof that the page holds the README it was made from, whole. README.md has its own tests (test_readme.py)."""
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
    "- Tested on macOS with Hermes Agent 1.0.7 and Mistral Vibe 3.2.7. The automated tests, which run against a local fake Mistral server, have passed on macOS and, in the GitHub Actions workflow, on Ubuntu. A real turn against Mistral was tried on macOS alone. Vibe 3.2.9 was also tried with a Mistral account, on macOS with Hermes Agent 1.1.1; Vibe 3.2.8 was tested against the local fake Mistral server on macOS, not with a Mistral account. Not tested on Windows.\n"
    "- Stock mode (without `--hermes-native`) is not validated on Vibe 3.2.7, 3.2.8 or 3.2.9.\n"
    "- Image inputs: a base64 data URL (PNG, JPEG, WebP or GIF, at most 10 MiB of base64 data per image) in an `image_url` part of a user message or a tool result is sent to Mistral, at its place in the message; Vibe keeps the 8 most recent images of a request. Links and file paths are never opened. An image that is not sent leaves a text note that says why. Vibe does not announce which models take images, so the plugin declares no vision support, and by default Hermes describes an attached image with its own vision tool first. To send images to the model itself, set `supports_vision: true` in Hermes' `config.yaml`, under `model` or, for one model, under its name in `providers.mistral-acp.models`; `agent.image_input_mode: native` alone is not enough (measured with Hermes 1.1.1: the image is still replaced by a description). When Mistral answers HTTP 400 \"Image input is not enabled for this model\", that call is sent once more with a text note in place of each image. Measured with the local fake Mistral server; sending an image was also tried with a Mistral account (see Images below).\n"
    "- Billing on a Mistral Vibe subscription is not guaranteed: see Billing below.\n"
    "- A network failure that lasts a whole turn can lead to 18 calls, measured with Hermes Agent 1.0.7 (see Errors below).\n"
    "\n"
    "How it was made: Hermes Agent ran the work and wrote the briefs and the prompts. Mistral Vibe (model Mistral 5 Flash) wrote the code and the tests into the repository; most prompts gave it the exact text to write. Every change was checked by the tests and reviewed adversarially by OpenAI Codex before it was committed: the 13 reviews that made the changes above took 19 Codex passes and found 7 issues, all fixed. After them the plugin had 354 tests; upstream had 28. The plugin was also tried for real through Hermes Agent 1.0.7 on a Mistral Vibe subscription. Docstrings and comments refer to review rounds (such as r11) and to criteria of review briefs (such as N7) that are not published.\n"
)
IMAGES = (
    "## Images\n"
    "\n"
    "By default Hermes describes an attached image in text before it calls Mistral. To send the image itself, set `supports_vision: true` for each model that should receive it, in Hermes' `config.yaml`:\n"
    "\n"
    "```yaml\n"
    "providers:\n"
    "  mistral-acp:\n"
    "    models:\n"
    "      mistral-5-0-flash:\n"
    "        supports_vision: true\n"
    "      mistral-large-4-0:\n"
    "        supports_vision: true\n"
    "```\n"
    "\n"
    "These commands write the same lines:\n"
    "\n"
    "```sh\n"
    "hermes config set providers.mistral-acp.models.mistral-5-0-flash.supports_vision true\n"
    "hermes config set providers.mistral-acp.models.mistral-large-4-0.supports_vision true\n"
    "```\n"
    "\n"
    "When `auxiliary.vision` in the same file names a vision backend, Hermes keeps describing the image, unless `agent.image_input_mode` is `native`.\n"
    "\n"
    "Attach an image in a conversation, or from a terminal:\n"
    "\n"
    "```sh\n"
    "hermes chat -Q --provider mistral-acp -m mistral-5-0-flash --image photo.png -q 'What does this image show?'\n"
    "```\n"
    "\n"
    "Screenshots Hermes takes while it browses work too, under two conditions:\n"
    "\n"
    "- The session has both the `browser` and the `terminal` toolsets: Hermes gives its `browser_exec` tool only to a session that also has `terminal`.\n"
    "- The code the model runs in `browser_exec` prints the path of the screenshot, as in `print(capture_screenshot())`. Hermes attaches the image only when that path is printed; without it, the model gets text alone. If a model says it received no image, ask it to print the path.\n"
    "\n"
    "Tried on 28 and 29 December 2026 on macOS with Hermes Agent 1.1.1, Vibe 3.2.9 and a Mistral account: `mistral-5-0-flash` and `mistral-large-4-0` both read the text and the shapes of a simple test image, attached with `--image` and in a browser screenshot. Other models, large photos and busy web pages were not tried with an account. The formats, the size limit and what happens to an image that is not sent are under \"Status and known limits\" above.\n"
)
INTRO = "The details behind the [README](../README.md), which installs the plugin step by step."
TAGLINE_START = "A community model provider that uses the local Mistral Vibe CLI over Agent Client Protocol (ACP)."
REQUIRES = ("Requires Hermes Agent (tested with **1.0.7**) and **Mistral Vibe 3.2.7**, **3.2.8** or **3.2.9**, "
            "the only Vibe versions validated with this plugin; Vibe 2.24.5 is no longer supported. The release was tested on "
            "macOS. Install one of these exact versions and sign in to Vibe first. The block below installs 3.2.7; "
            "the README installs 3.2.9. Both were tried with a Mistral account, 3.2.8 was not. To install 3.2.8 or "
            "3.2.9 instead, write `requirements-vibe-3.2.8.txt` or `requirements-vibe-3.2.9.txt` in place of "
            "`requirements-vibe.txt` in its last line:")
INSTALL_LINE = "hermes plugins install adrione/hermes-mistral-vibe --enable"
UPSTREAM_SENTENCE = ("`hermes plugins install Thorballer/hermes-mistral-acp` installs the upstream plugin instead, "
                     "which needs Mistral Vibe 2.24.5.")
HEADINGS = [
    "## About this fork",
    "## Install",
    "## Images",
    "## Diagnose",
    "## Machine without a screen",
    "## Sign out",
    "## Security, privacy and compatibility",
    "## Billing and the `--hermes-native` fallback",
    "## Timeouts",
    "## Errors",
    "## Development",
]
INSTALL_PARTS = ["### Folders and variables", "### Models", "### Context windows", "### Reasoning levels"]
SESSION_FOLDERS = ("- Vibe 3.2.7 keeps a small folder for every turn under `logs/session/plugins/data/` in its "
                   "`VIBE_HOME` (a few kilobytes each) and does not remove it. You can delete that `data` folder "
                   "while Hermes is stopped.")

# The page is the README of version 2.3.0 with these edits, as (before, after) pairs: three sentences that trials with a
# Mistral account made out of date, the title and the line below it, four headings, and the section on images. Undoing them,
# the last first, gives that README back, whose sha256 is README_230_SHA256: no other word of it changed, and none is
# lost. A later edit of the page adds its pair here.
REFERENCE_EDITS = [
    ("# Mistral Vibe ACP for Hermes Agent\n\n" + TAGLINE_START,
     "# Mistral Vibe ACP for Hermes Agent: reference\n\n" + INTRO + "\n\n" + TAGLINE_START),
    ("Vibe 3.2.8 and 3.2.9 were tested against the local fake Mistral server on macOS, not with a Mistral account.",
     "Vibe 3.2.9 was also tried with a Mistral account, on macOS with Hermes Agent 1.1.1; Vibe 3.2.8 was tested against the local fake Mistral server on macOS, not with a Mistral account."),
    ("in place of each image. Measured with the local fake Mistral server.",
     "in place of each image. Measured with the local fake Mistral server; sending an image was also tried with a Mistral account (see Images below)."),
    ("The block below installs 3.2.7, the version tried with a Mistral account; to install 3.2.8 or 3.2.9 instead, write",
     "The block below installs 3.2.7; the README installs 3.2.9. Both were tried with a Mistral account, 3.2.8 was not. To install 3.2.8 or 3.2.9 instead, write"),
    ("\nThe block installs the plugin first:",
     "\n### Folders and variables\n\nThe block installs the plugin first:"),
    ("\nSelect **Mistral Vibe (subscription)** in",
     "\n### Models\n\nSelect **Mistral Vibe (subscription)** in"),
    ("\nHermes uses a context window for",
     "\n### Context windows\n\nHermes uses a context window for"),
    ("\nVibe also announces the reasoning levels",
     "\n### Reasoning levels\n\nVibe also announces the reasoning levels"),
    ("\n## Diagnose\n", "\n" + IMAGES + "\n## Diagnose\n"),
]
README_230_SHA256 = "97d3e3536a9910a77cf95ba5ce65861a31fe32fe6c8a0c8088bb4a7758ee62f8"


def undo(text, edits):
    """`text` with the (before, after) pairs of `edits` undone, the last pair first."""
    for old, new in reversed(edits):
        text = text.replace(new, old)
    return text


class ReferenceTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
        self.lines = self.text.split("\n")

    def section(self, heading):
        start = self.lines.index(heading)
        end = next(i for i in range(start + 1, len(self.lines)) if self.lines[i].startswith("## "))
        return "\n".join(self.lines[start:end])

    def test_about_section_text(self):
        self.assertEqual(self.section("## About this fork"), ABOUT)
        self.assertEqual(self.text.count(ABOUT), 1)

    def test_about_section_place(self):
        self.assertEqual(self.lines[:4], ["# Mistral Vibe ACP for Hermes Agent: reference", "", INTRO, ""])
        self.assertTrue(self.lines[4].startswith(TAGLINE_START))
        self.assertEqual(self.lines[5], "")
        self.assertEqual(self.lines[6], "## About this fork")
        self.assertEqual([line for line in self.lines if line.startswith("## ")], HEADINGS)
        self.assertEqual(self.lines.index("## Install"), 6 + len(ABOUT.split("\n")))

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

    def test_images_section(self):
        self.assertEqual(self.section("## Images"), IMAGES)
        self.assertEqual(self.text.count(IMAGES), 1)
        self.assertTrue(IMAGES.isascii())

    def test_install_parts(self):
        self.assertEqual([line for line in self.lines if line.startswith("###")], INSTALL_PARTS)
        self.assertEqual([line for line in self.section("## Install").split("\n") if line.startswith("###")], INSTALL_PARTS)

    def test_the_whole_readme_is_here(self):
        """Each edit once, the sentences they replace gone, and the README of version 2.3.0 back once they are undone."""
        self.assertEqual(len(REFERENCE_EDITS), 9)
        for old, new in REFERENCE_EDITS:
            with self.subTest(text=new[:60]):
                self.assertEqual(self.text.count(new), 1)
                self.assertEqual(self.text.count(old), int(old in new))
        before = undo(self.text, REFERENCE_EDITS)
        self.assertEqual(hashlib.sha256(before.encode("utf-8")).hexdigest(), README_230_SHA256)


if __name__ == "__main__":
    unittest.main()
