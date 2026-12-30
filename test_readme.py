"""README.md: its headings in order, and what it names against the repository: the commands of the setup prompt and of the
install by hand, the files, folders, variables, models and versions they name, the doctor's lines it shows, the image limits,
and its links to docs/reference.md. No network, no Vibe, no Hermes."""
import ast
import importlib.util
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REFERENCE = "docs/reference.md"
HEADINGS = [
    "# Mistral Vibe ACP for Hermes Agent",
    "## Quick setup: let Hermes do it",
    "## Install by hand",
    "## Use it",
    "## Send images",
    "## Update or remove",
    "## If something does not work",
    "## Good to know",
    "## Credits",
]
PLUGIN_FOLDER = "~/.hermes/plugins/mistral-acp"
VIBE_FOLDER = "~/.local/share/hermes-mistral-acp/tools/mistral-vibe"
LOCK = "ci/requirements-vibe-3.2.9.txt"
MODELS = ["mistral-5-0-flash", "mistral-large-4-0"]
INSTALL = "hermes plugins install adrione/hermes-mistral-vibe --enable"
VENV = f"python3.12 -m venv --clear {VIBE_FOLDER}"
PIP = f"{VIBE_FOLDER}/bin/python -m pip install --require-hashes -r {PLUGIN_FOLDER}/{LOCK}"
SIGN_IN = "./vibe-acp-local --sign-in"
DOCTOR = "./vibe-acp-local --doctor"
IMAGES_ON = [f"hermes config set providers.mistral-acp.models.{model}.supports_vision true" for model in MODELS]
FIRST_CALL = "hermes -z 'Reply with OK.' --provider mistral-acp -m mistral-5-0-flash"
ANCHOR = "billing-and-the---hermes-native-fallback"
# Words of older versions of the README, or of the upstream one, that neither page may hold again.
GONE = ("0.23.4", "or newer", "hermes plugins install Thorballer/hermes-mistral-acp --enable", "<commit>", " --ref ",
        "The process does not inherit a Hermes `MISTRAL_API_KEY`.", "before any uv tool", "(uv tool dir)",
        "`uv tool dir` or `default`", "deepseek-v4-1-flash-1017", "zai-glm", "Mistral Large 4", "GLM 5.3", "DeepSeek",
        "**Mistral Vibe (ACP)**", "has not run yet", "Not tested on Linux", "Hermes refuses each permission request",
        "Ubuntu and macOS", "python3 -m unittest discover -p 'test_*.py'", "Image inputs are not supported")


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def anchor(heading):
    """The anchor GitHub gives a heading: lower case, only letters, digits, `_`, `-` and spaces kept, spaces as `-`."""
    return re.sub(r"[^\w\- ]", "", heading.lstrip("#").strip().lower()).replace(" ", "-")


def literal(name, variable):
    """The value of a module-level assignment, read without importing the module."""
    found = [node.value for node in ast.parse(read(name)).body
             if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == variable]
    assert len(found) == 1, (name, variable, len(found))
    return found[0]


def load(name):
    spec = importlib.util.spec_from_file_location(f"readme_test_{name}", ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReadmeCase(unittest.TestCase):
    """The parts of README.md. No tests here."""

    def setUp(self):
        self.text = read("README.md")
        self.lines = self.text.split("\n")
        prompt = self.blocks("## Quick setup: let Hermes do it", "text")
        self.assertEqual(len(prompt), 1)
        self.prompt = prompt[0]
        self.steps = dict(re.findall(r"(?ms)^(\d)\. (.*?)(?=^\d\. |\Z)", self.prompt))

    def section(self, heading):
        start = self.lines.index(heading)
        end = next((i for i in range(start + 1, len(self.lines)) if self.lines[i].startswith("## ")), len(self.lines))
        return "\n".join(self.lines[start:end])

    def blocks(self, heading, language):
        """The code blocks of a section, without the indentation of a list item."""
        return ["\n".join(line.removeprefix("   ") if indent else line for line in body.split("\n")[:-1])
                for indent, body in re.findall(rf"(?ms)^(   )?```{language}\n(.*?)^(?:   )?```$", self.section(heading))]

    def commands(self, heading):
        """The command lines of a section, each on one line."""
        return "\n".join(self.blocks(heading, "sh")).replace(" \\\n  ", " ").split("\n")


class ReadmeTest(ReadmeCase):
    def test_headings(self):
        fenced = re.sub(r"(?ms)^ *```.*?^ *```$", "", self.text)
        self.assertEqual([line for line in fenced.split("\n") if line.startswith("#")], HEADINGS)

    def test_words_that_are_gone(self):
        for name in ("README.md", REFERENCE):
            text = read(name)
            for words in GONE:
                with self.subTest(name=name, words=words):
                    self.assertNotIn(words, text)
        for words in ("/Users/", "TODO", "\u2014", "\u2013"):
            with self.subTest(words=words):
                self.assertNotIn(words, self.text)

    def test_commands_of_the_prompt(self):
        """Steps 1 to 8, and the commands of each."""
        self.assertEqual(list(self.steps), [str(n) for n in range(1, 9)])
        lines = {n: re.findall(r"(?m)^   (\S.*)$", step) for n, step in self.steps.items()}
        self.assertEqual(lines, {"1": [], "2": [INSTALL], "3": [VENV, PIP], "4": [], "5": [], "6": IMAGES_ON,
                                 "7": [FIRST_CALL], "8": []})
        self.assertIn(f"from {PLUGIN_FOLDER}, run {SIGN_IN} in the background", self.steps["4"])
        self.assertIn(f"from the same folder with {DOCTOR} ", self.steps["5"])
        self.assertEqual(re.findall(r"\./\S+ --\S+", self.prompt), [SIGN_IN, DOCTOR])

    def test_commands_by_hand_are_those_of_the_prompt(self):
        self.assertEqual(self.commands("## Install by hand"),
                         [INSTALL, VENV, PIP, f"cd {PLUGIN_FOLDER}", SIGN_IN, DOCTOR])
        self.assertEqual(self.commands("## Send images")[:2], IMAGES_ON)
        self.assertEqual(self.commands("## Use it"), [FIRST_CALL])

    def test_the_other_commands(self):
        self.assertEqual(self.commands("## Send images")[2:],
                         ["hermes chat --provider mistral-acp -m mistral-5-0-flash --image photo.png "
                          "-q 'What does this image show?'"])
        self.assertEqual(self.commands("## Update or remove"),
                         ["hermes plugins update mistral-acp", "./vibe-acp-local --sign-out",
                          "hermes plugins remove mistral-acp"])
        self.assertIn(f"sign out first, from `{PLUGIN_FOLDER}`:", self.section("## Update or remove"))

    def test_files(self):
        """The lock is there and installs Vibe 3.2.9; the launcher is there, can be run and knows each option; the plugin's
        folder has its name."""
        self.assertEqual(set(re.findall(rf"{re.escape(PLUGIN_FOLDER)}/([^\s`]+)", self.text)), {LOCK})
        self.assertIn("\nmistral-vibe==3.2.9 \\\n", read(LOCK))
        self.assertTrue(os.access(ROOT / "vibe-acp-local", os.X_OK))
        options = set(re.findall(r"\./vibe-acp-local (--[a-z-]+)", self.text))
        self.assertEqual(options, {"--sign-in", "--doctor", "--sign-out"})
        for option in options:
            with self.subTest(option=option):
                self.assertIn(f'"{option}"', read("vibe-acp-local"))
        self.assertIn(f"\nname: {PLUGIN_FOLDER.rsplit('/', 1)[1]}\n", "\n" + read("plugin.yaml"))

    def test_links(self):
        """Each link inside the repository names a file, and its anchor a heading of that file."""
        links = [link for link in re.findall(r"\]\(([^)]+)\)", self.text) if "://" not in link]
        self.assertEqual(links, [f"{REFERENCE}#{ANCHOR}", REFERENCE])
        headings = [line for line in read(REFERENCE).split("\n") if line.startswith("#")]
        self.assertIn(ANCHOR, [anchor(line) for line in headings])
        self.assertEqual([line for line in headings if anchor(line) == ANCHOR],
                         ["## Billing and the `--hermes-native` fallback"])
        self.assertIn("](../README.md)", read(REFERENCE))

    def test_what_good_to_know_sends_to_the_reference(self):
        headings = [line for line in read(REFERENCE).split("\n") if line.startswith("#")]
        self.assertIn("(other folders, timeouts, errors, security, development)", self.section("## Good to know"))
        for heading in ("### Folders and variables", "## Timeouts", "## Errors",
                        "## Security, privacy and compatibility", "## Development"):
            with self.subTest(heading=heading):
                self.assertIn(heading, headings)

    def test_what_the_plugins_messages_send_to_the_readme(self):
        """Two messages of the plugin name the README: one its Install section, one how to sign in."""
        message = ast.literal_eval(literal("__init__.py", "NOT_STARTED_MESSAGE"))
        self.assertIn("see the Install section of the plugin's README.", message)
        self.assertEqual([line for line in HEADINGS if line.startswith("## Install")], ["## Install by hand"])
        self.assertIn("vibe-acp-local --sign-in, from the plugin's \"\n", read("__init__.py"))
        self.assertIn(SIGN_IN, self.commands("## Install by hand"))

    def test_versions_and_names(self):
        self.assertIn('\nrequires_hermes: ">=1.0.7"\n', read("plugin.yaml"))
        session = load("vibe_session_model")
        self.assertEqual((session.SUPPORTED_VERSION, session.VALIDATED_VERSIONS[-1]), ("3.2.7", "3.2.9"))
        self.assertIn("Hermes Agent 1.0.7 or later, Mistral Vibe 3.2.7 or later (tested up to 3.2.9, installed below), "
                      "Python 3.12 ", self.text)
        self.assertIn("Hermes Agent 1.0.7 or later and Python 3.12 ", self.steps["1"])
        self.assertIn("display_name='Mistral Vibe (subscription)',", read("__init__.py"))
        self.assertEqual(self.section("## Use it").count("**Mistral Vibe (subscription)**"), 2)

    def test_models(self):
        """The plugin knows both ids, and the README names no other."""
        self.assertLessEqual(set(MODELS), set(ast.literal_eval(literal("__init__.py", "CONTEXT_LENGTHS"))))
        named = re.findall(r"mistral-(?:\d|large|medium|small)[\w-]*", self.text)
        self.assertEqual(set(named), set(MODELS))
        self.assertIn("such as `mistral-5-0-flash` and `mistral-large-4-0`.", self.section("## Use it"))

    def test_image_limits(self):
        self.assertIn("\nPNG, JPEG and WebP are accepted, up to 10 MiB per image once encoded.\n", self.text)
        mimes = ast.literal_eval(literal("vibe_native_completion.py", "_IMAGE_MIMES"))
        self.assertLessEqual({"image/png", "image/jpeg", "image/webp"}, set(mimes))
        limit = compile(ast.Expression(literal("vibe_native_completion.py", "_IMAGE_MAX_B64")), "limit", "eval")
        self.assertEqual(eval(limit, {"__builtins__": {}}), 10 * 1024 * 1024)


class ReadmeSetupTest(ReadmeCase):
    """The commands against the launcher and the doctor, in a throwaway home."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name

    def doctor(self, **extra):
        return subprocess.run([str(ROOT / "vibe-acp-local"), "--doctor"], stdin=subprocess.DEVNULL, capture_output=True,
                              env={"HOME": self.home, "PATH": "/usr/bin:/bin", **extra}, text=True, timeout=60).stdout

    def test_vibe_folder(self):
        """The folder the README fills is where the launcher looks for Vibe, with and without XDG_DATA_HOME, read as step 1
        says."""
        self.assertIn("If HERMES_HOME or XDG_DATA_HOME is set, use it in place of ~/.hermes or ~/.local/share below.",
                      self.steps["1"])
        for extra, share in (({}, "/.local/share"), ({"XDG_DATA_HOME": self.home + "/data"}, "/data")):
            with self.subTest(extra=sorted(extra)):
                python = VIBE_FOLDER.replace("~/.local/share", self.home + share) + "/bin/python"
                self.assertEqual(self.doctor(**extra).splitlines()[-1], f"FAIL vibe-python: not found at {python}")

    def test_variables(self):
        """Step 1 asks the user about each variable that sends the launcher to another Vibe or another sign-in; the launcher
        reads three others only."""
        names = ["VIBE_HOME", "MISTRAL_ACP_VIBE_HOME", "MISTRAL_ACP_VIBE_TOOL_DIR"]
        self.assertIn(f"or if {names[0]}, {names[1]} or {names[2]} is set, ask me before you go on.", self.steps["1"])
        self.assertEqual(set(re.findall(r"\$\{([A-Z_]+):-\}", read("vibe-acp-local"))),
                         {*names, "HOME", "XDG_DATA_HOME", "VIBE_CLI_OIDC_FLOW"})
        for name in names:
            with self.subTest(name=name):
                self.assertIn(f"{self.home}/other ({name})\n", self.doctor(**{name: self.home + "/other"}))

    def test_step_2_repairs_a_broken_folder(self):
        """The table sends `FAIL vibe-python` to step 2: its first command, run with this Python, works again on a folder
        whose Python is a dead link."""
        python = Path(VIBE_FOLDER.replace("~", self.home)) / "bin" / "python"
        python.parent.mkdir(parents=True)
        for name in ("python", "python3", "python3.12"):
            (python.parent / name).symlink_to("/nonexistent/python3.12")
        self.assertIn("\nFAIL vibe-python: ", self.doctor())
        arguments = shlex.split(self.commands("## Install by hand")[1].replace("~", self.home))
        self.assertEqual(arguments[0], "python3.12")
        subprocess.run([sys.executable, *arguments[1:], "--without-pip"], check=True, capture_output=True, timeout=120)
        self.assertTrue(os.access(python, os.X_OK))

    def test_doctor_lines(self):
        """The lines the README shows are the last ones of a good report, word for word."""
        shown = self.blocks("## Install by hand", "text")
        self.assertEqual(len(shown), 1)
        doctor = load("doctor")
        report, code = doctor.format_report([
            doctor.check_python(),
            doctor.check_version(lambda name: "3.2.9"),
            doctor.check_internals(lambda: []),
            doctor.check_sign_in(lambda: {"authenticated": True, "authState": "os_keyring"}),
        ])
        self.assertEqual((report.split("\n")[1:], code), (shown[0].split("\n"), 0))

    def test_troubleshooting(self):
        """Each row names a line the doctor or the launcher prints, and the step that redoes it."""
        rows = re.findall(r"(?m)^\| `(FAIL [a-z-]+)` \| (.+) \|$", self.section("## If something does not work"))
        self.assertEqual(rows, [
            ("FAIL vibe-python", "Install Vibe again (step 2)"),
            ("FAIL vibe-version", "Install Vibe 3.2.9 (step 2), or update the plugin if your Vibe is newer"),
            ("FAIL sign-in", "Sign in again (step 3)"),
        ])
        doctor = load("doctor")
        failed = [doctor.check_version(lambda name: "3.2.10"), doctor.check_sign_in(lambda: {"authenticated": False})]
        self.assertEqual([line.split(":")[0] for line in doctor.format_report(failed)[0].split("\n")],
                         [rows[1][0], rows[2][0]])
        self.assertIn(f"\n{rows[0][0]}: not found at ", self.doctor())
        items = dict(re.findall(r"(?ms)^(\d)\. (.*?)(?=^\d\. |\Z)", self.section("## Install by hand")))
        self.assertEqual(sorted(items), ["1", "2", "3", "4"])
        self.assertIn("-m pip install", items["2"])
        self.assertIn(SIGN_IN, items["3"])


if __name__ == "__main__":
    unittest.main()
