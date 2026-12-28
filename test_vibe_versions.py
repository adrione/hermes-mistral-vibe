"""The Vibe versions the plugin validates: one hashed lock per version in `ci/`, and the workflow's test job, which
installs each lock on Ubuntu, one matrix row per version. Standard library only: this file runs under both root gates.
"""
import hashlib
import re
import unittest
from pathlib import Path

import vibe_session_model

ROOT = Path(__file__).resolve().parent
# version -> (lock, its sha256, the mistralai-vibe-harness it pins)
LOCKS = {
    "3.2.7": ("ci/requirements-vibe.txt", "0185de68b9da672ce062f01f835a3ed56c18cb49369dd20b1fee626ae04f1775", "0.1.49"),
    "3.2.8": ("ci/requirements-vibe-3.2.8.txt", "dec91017a91ce566fad086510861c0551fa9e203316531100f25687b75f28f4c",
              "0.1.53"),
    "3.2.9": ("ci/requirements-vibe-3.2.9.txt", "4d2046105d51a114ace94c0d4b7b5066ef1419797f3acd2bebc6d11e559a730b",
              "0.1.53"),
}
CHANGED = ("mistral-vibe", "mistralai-vibe-harness")
REQUIREMENT = re.compile(r"([a-z0-9][a-z0-9._-]*)==(\S+)")
MATRIX = (
    "      matrix:\n"
    "        include:\n"
    "          - os: ubuntu-latest\n"
    "            vibe: \"3.2.7\"\n"
    "            lock: ci/requirements-vibe.txt\n"
    "          - os: ubuntu-latest\n"
    "            vibe: \"3.2.8\"\n"
    "            lock: ci/requirements-vibe-3.2.8.txt\n"
    "          - os: ubuntu-latest\n"
    "            vibe: \"3.2.9\"\n"
    "            lock: ci/requirements-vibe-3.2.9.txt\n"
)
VENV_STEP = (
    "      - name: Vibe venv (hashed Vibe ${{ matrix.vibe }})\n"
    "        working-directory: plugin\n"
    "        env:\n"
    "          VIBE_LOCK: ${{ matrix.lock }}\n"
    "        run: |\n"
    "          python3.12 -m venv $GITHUB_WORKSPACE/venv-vibe\n"
    "          $GITHUB_WORKSPACE/venv-vibe/bin/python -m pip install --require-hashes -r \"$VIBE_LOCK\"\n"
)
ROW = re.compile(r"          - os: (\S+)\n            vibe: \"([^\"]+)\"\n            lock: (\S+)\n")


def lock_blocks(text):
    """A uv lock as {name: block}: each block is its `name==version` line and the indented lines below it (hashes and
    `# via` lines), joined as written. Also returns the header comment lines and any line that fits neither."""
    blocks, header, strays = {}, [], []
    name = None
    for line in text.split("\n"):
        if line.startswith(" "):
            if name is None:
                strays.append(line)
            else:
                blocks[name].append(line)
            continue
        name = None
        if line.startswith("#") and not blocks:
            header.append(line)
        elif line:
            match = REQUIREMENT.match(line)
            if match is None or match.group(1) in blocks:
                strays.append(line)
            else:
                name = match.group(1)
                blocks[name] = [line]
    return {key: "\n".join(value) for key, value in blocks.items()}, header, strays


class VibeVersionsTest(unittest.TestCase):
    def read_lock(self, version):
        rel, digest, _ = LOCKS[version]
        data = (ROOT / rel).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
        return lock_blocks(data.decode("utf-8"))

    def test_validated_versions(self):
        self.assertEqual(vibe_session_model.SUPPORTED_VERSION, "3.2.7")
        self.assertEqual(vibe_session_model.VALIDATED_VERSIONS, ("3.2.7", "3.2.8", "3.2.9"))
        self.assertEqual(tuple(LOCKS), vibe_session_model.VALIDATED_VERSIONS)

    def test_one_lock_per_version(self):
        found = sorted(path.name for path in (ROOT / "ci").iterdir() if path.name.startswith("requirements-vibe"))
        self.assertEqual(found, ["requirements-vibe-3.2.8.txt", "requirements-vibe-3.2.9.txt",
                                 "requirements-vibe.txt"])
        self.assertEqual(LOCKS[vibe_session_model.SUPPORTED_VERSION][0], "ci/requirements-vibe.txt")
        names = {}
        for version, (rel, _, harness) in LOCKS.items():
            with self.subTest(lock=rel):
                blocks, header, strays = self.read_lock(version)
                self.assertEqual(strays, [])
                self.assertEqual(len(header), 2)
                self.assertEqual(len(blocks), 103)
                pins = [line for block in blocks.values() for line in block.split("\n")
                        if line.startswith(("mistral-vibe==", "mistralai-vibe-harness=="))]
                self.assertEqual(pins, [f"mistral-vibe=={version} \\", f"mistralai-vibe-harness=={harness} \\"])
                self.assertEqual(sum(block.count("mistral-vibe==") for block in blocks.values()), 1)
                names[version] = blocks
        for version in ("3.2.8", "3.2.9"):
            self.assertEqual(sorted(names["3.2.7"]), sorted(names[version]))
            for name in names["3.2.7"]:
                with self.subTest(version=version, package=name):
                    if name in CHANGED:
                        self.assertNotEqual(names["3.2.7"][name], names[version][name])
                    else:
                        self.assertEqual(names["3.2.7"][name], names[version][name])
        # 3.2.8 and 3.2.9 need the same harness version: only the mistral-vibe block differs between their locks.
        self.assertEqual([name for name in names["3.2.8"] if names["3.2.8"][name] != names["3.2.9"][name]],
                         ["mistral-vibe"])

    def test_workflow_matrix(self):
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertEqual(text.count(MATRIX), 1)
        rows = ROW.findall(MATRIX)
        self.assertEqual(len(rows), 3)
        self.assertEqual(sorted({vibe for _, vibe, _ in rows}), list(vibe_session_model.VALIDATED_VERSIONS))
        for system, vibe, lock in rows:
            with self.subTest(system=system, vibe=vibe):
                self.assertEqual(lock, LOCKS[vibe][0])
                self.assertEqual(system, "ubuntu-latest")
        self.assertEqual(sorted(vibe for system, vibe, _ in rows if system == "ubuntu-latest"),
                         ["3.2.7", "3.2.8", "3.2.9"])
        self.assertEqual(text.count(VENV_STEP), 1)
        self.assertEqual(text.count("VIBE_LOCK"), 2)
        self.assertEqual(text.count("requirements-vibe"), 3)
        self.assertEqual(text.count("${{ matrix.lock }}"), 1)


    def test_matrix_is_ubuntu_only(self):
        """The test job's matrix, read from the workflow itself: one `ubuntu-latest` row per validated Vibe version,
        in the order of VALIDATED_VERSIONS, each with that version's lock; no other `os:` key, no `runs-on:` but the
        test job's `${{ matrix.os }}` and the nightly job's `ubuntu-latest`, and no line names macOS."""
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        rows = ROW.findall(text)
        self.assertEqual([vibe for _, vibe, _ in rows], list(vibe_session_model.VALIDATED_VERSIONS))
        for system, vibe, lock in rows:
            with self.subTest(vibe=vibe):
                self.assertEqual(system, "ubuntu-latest")
                self.assertEqual(lock, LOCKS[vibe][0])
        self.assertEqual(len(re.findall(r"^[ -]*os:", text, re.M)), len(rows))
        self.assertEqual(re.findall(r"^ *runs-on: *(.*)$", text, re.M), ["${{ matrix.os }}", "ubuntu-latest"])
        self.assertNotIn("macos", text.lower())


if __name__ == "__main__":
    unittest.main()
