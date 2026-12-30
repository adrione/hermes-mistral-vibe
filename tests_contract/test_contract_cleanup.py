"""Tests T2 to T4 (brief C2 to C4): the contract tests start each launcher in a process group of its own, end that
whole group, then remove their folder with vibe_process.remove, which also empties the read-only folders Vibe 3.2.7
makes; the texts that still named Vibe 2.24.5 or a removed start; the sentences of docs/reference.md on the
nightly job.

T2 (a) runs the real launcher and the real Vibe 3.2.7 wheel against the local fake, like test_contract_wire.py; the
other process tests start /bin/sh and /bin/sleep only, in groups of their own. A test signals only processes it
started itself, and removes only folders vibe_process.temp_folder made for it.
"""
import ast
import os
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_contract_wire import VibeContractCase

try:
    import vibe_process
except ImportError:  # tests_contract/vibe_process.py is what this review adds
    vibe_process = None

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LATE = 3.0
READY_LIMIT = 10.0
# Built from two pieces each, so that this file does not hold them.
POPEN_CALL = "subprocess." + "Popen("
MKDTEMP_CALL = "tempfile." + "mkdtemp("
RMTREE_CLEANUP = "addCleanup(" + "shutil.rmtree"
LAUNCHER_FILES = [
    "test_contract_lifecycle.py",
    "test_contract_models.py",
    "test_contract_native3.py",
    "test_contract_own_home.py",
    "test_contract_sign_in.py",
    "test_contract_stall.py",
    "test_contract_usage.py",
    "test_contract_wire.py",
]
FOLDER_FILES = sorted(LAUNCHER_FILES + ["test_contract_sign_out.py"])
# The files whose start() registers the stop of the launcher it starts.
CLEANUP_STARTS = ["test_contract_models.py", "test_contract_native3.py", "test_contract_own_home.py",
                  "test_contract_sign_in.py", "test_contract_stall.py", "test_contract_wire.py"]
# A group member that ignores SIGTERM and would write `late` 3 seconds later; `ready` once its trap is set.
STRAGGLER = "(trap '' TERM; : > ready; sleep 3; : > late) & wait"
WHEEL_DOCSTRING = "The real Vibe 3.2.7 wheel, reached through the launcher."
LIFECYCLE_DOCSTRING = ("r8: warm sessions closed at the end of each lease and warm processes recycled, on the real "
                       "launcher and Vibe 3.2.7\nagainst the fake (brief criteria 1 to 4, tests L6 and L7).")
FAKE_FIRST_LINE = "Local fake of the Mistral endpoints that Vibe 3.2.7 calls, for the contract tests only."
MODELS_DOCSTRING = (
    "r10 contract tests: the models Vibe 3.2.7 offers and the MISTRAL_ACP_VIBE_TOOL_DIR variable, on the real\n"
    "launcher and the real wheel against the local fake (brief criteria 1, 2 and 6, tests C1 and C2).\n"
    "\n"
    "They run under the Python that has mistral-vibe 3.2.7 installed (the contract gate). C1 uses "
    "VibeContractCase.start,\n"
    "which names the tools folder in MISTRAL_ACP_VIBE_TOOL_DIR; C2 does the same and also points UV_TOOL_DIR at an "
    "empty\n"
    "folder, which the launcher never reads.\n"
)
NIGHTLY_SENTENCES = [
    "That job fails only when the doctor's `internals` line does not say `OK`: no Mistral account is signed in on the "
    "runner, so the `sign-in` line never says `OK` there, and the `vibe-version` line says `FAIL` for any Vibe but "
    "3.2.7, 3.2.8 and 3.2.9.",
    "The job's log shows every line of the report.",
]


def module_docstring(rel):
    return ast.get_docstring(ast.parse((ROOT / rel).read_text(encoding="utf-8")), clean=False)


def mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


class ProcessCase(unittest.TestCase):
    """Helpers: a throwaway folder, a recorder of every os.killpg call made during stop(). No tests in this class."""

    def setUp(self):
        self.assertIsNotNone(vibe_process, "tests_contract/vibe_process.py is missing")
        self.tmp = vibe_process.temp_folder()
        self.addCleanup(vibe_process.remove, self.tmp)

    def start_straggler(self):
        """A /bin/sh leader whose background child ignores SIGTERM; returns once the child's trap is set."""
        proc = vibe_process.start(["/bin/sh", "-c", STRAGGLER], cwd=self.tmp, stdin=subprocess.DEVNULL)
        self.addCleanup(self.last_resort, proc)
        end = time.monotonic() + READY_LIMIT
        while not (self.tmp / "ready").exists():
            self.assertLess(time.monotonic(), end, "the straggler never set its trap")
            time.sleep(0.05)
        return proc

    def last_resort(self, proc):
        """Cleanup if a test failed before its own stop(): stop() is the only code that signals the group."""
        if proc.returncode is None:
            vibe_process.stop(proc, settle=2.0)

    def recorded_stop(self, proc, **options):
        """vibe_process.stop(proc, **options); return each os.killpg call as (group, signal, proc.returncode then)."""
        calls = []
        real = os.killpg

        def record(group, sig):
            calls.append((group, sig, proc.returncode))
            return real(group, sig)

        with patch.object(vibe_process.os, "killpg", side_effect=record):
            vibe_process.stop(proc, **options)
        return calls


class StopTest(ProcessCase):
    """T2 (b) to (d) and the signal rules of criterion 7."""

    def test_start_makes_a_group_of_its_own(self):
        proc = vibe_process.start(["/bin/sleep", "30"], stdin=subprocess.DEVNULL)
        self.addCleanup(self.last_resort, proc)
        self.assertEqual(os.getpgid(proc.pid), proc.pid)
        self.assertNotEqual(proc.pid, os.getpgrp())
        vibe_process.stop(proc)
        self.assertEqual(proc.returncode, -signal.SIGTERM)

    def test_member_that_ignores_sigterm_is_ended(self):
        """T2 (b): the group is empty when stop() returns, and the member's late write never happens."""
        proc = self.start_straggler()
        vibe_process.stop(proc, settle=1)
        self.assertIsNotNone(proc.returncode)
        with self.assertRaises(ProcessLookupError):
            os.killpg(proc.pid, 0)
        time.sleep(LATE + 0.5)
        self.assertFalse((self.tmp / "late").exists())

    def test_real_signals_only_before_the_leader_is_reaped(self):
        """Criterion 7: every signal but 0 goes to the leader's own group while the leader is not reaped."""
        proc = self.start_straggler()
        calls = self.recorded_stop(proc, settle=1)
        self.assertGreater(len(calls), 0)
        self.assertEqual({group for group, _, _ in calls}, {proc.pid})
        self.assertNotIn(proc.pid, (0, 1, os.getpgrp()))
        real = [(sig, code) for _, sig, code in calls if sig != 0]
        self.assertEqual(real[0][0], signal.SIGTERM)
        self.assertIn(signal.SIGKILL, [sig for sig, _ in real])
        self.assertEqual({code for _, code in real}, {None})
        after = [sig for _, sig, code in calls if code is not None]
        self.assertGreater(len(after), 0)
        self.assertEqual(set(after), {0})
        self.assertFalse((self.tmp / "late").exists())

    def test_no_signal_once_the_caller_reaped_the_leader(self):
        """Criterion 7: a leader the caller already reaped gets no signal but the existence check."""
        proc = vibe_process.start(["/bin/sh", "-c", "exit 7"], stdin=subprocess.DEVNULL)
        self.assertEqual(proc.wait(10), 7)
        calls = self.recorded_stop(proc, settle=1)
        self.assertGreater(len(calls), 0)
        self.assertEqual({(group, sig) for group, sig, _ in calls}, {(proc.pid, 0)})

    def test_exit_status_stays_with_popen(self):
        """Criterion 7: stop() waits for the leader without reaping it; Popen reaps it and keeps its exit status."""
        proc = vibe_process.start(["/bin/sh", "-c", "exit 7"], stdin=subprocess.DEVNULL)
        time.sleep(0.5)
        self.assertIsNone(proc.returncode)
        vibe_process.stop(proc)
        self.assertEqual(proc.returncode, 7)

    def test_refuses_a_process_it_did_not_start(self):
        """T2 (c): a Popen made elsewhere is refused before any signal, and keeps running."""
        make = subprocess.Popen  # deliberately not vibe_process.start
        proc = make(["/bin/sleep", "30"], stdin=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        with patch.object(vibe_process.os, "killpg") as killpg:
            for other in (proc, object(), 1, None):
                with self.subTest(other=type(other).__name__), self.assertRaises(RuntimeError):
                    vibe_process.stop(other)
        killpg.assert_not_called()
        self.assertIsNone(proc.poll())

    def test_refuses_a_changed_pid(self):
        """Criterion 7: never group 0, 1, the caller's own group, any pid but the one start() recorded, or a process
        start() made in another process."""
        proc = vibe_process.start(["/bin/sleep", "30"], stdin=subprocess.DEVNULL)
        pid = proc.pid
        self.addCleanup(self.last_resort, proc)
        try:
            with patch.object(vibe_process.os, "killpg") as killpg:
                for bad in (0, 1, os.getpgrp(), os.getpid(), pid + 1):
                    with self.subTest(pid=bad), self.assertRaises(RuntimeError):
                        proc.pid = bad
                        vibe_process.stop(proc)
                proc.pid = pid
                with patch.object(vibe_process.os, "getpid", return_value=os.getpid() + 1):
                    with self.subTest(caller="another process"), self.assertRaises(RuntimeError):
                        vibe_process.stop(proc)
            killpg.assert_not_called()
        finally:
            proc.pid = pid
        self.assertIsNone(proc.poll())
        vibe_process.stop(proc)
        self.assertEqual(proc.returncode, -signal.SIGTERM)

    def test_second_stop_sends_nothing(self):
        """Criterion 7: once stop() has seen the group empty, a later stop() of the same process sends no signal."""
        proc = vibe_process.start(["/bin/sleep", "30"], stdin=subprocess.DEVNULL)
        self.addCleanup(self.last_resort, proc)
        self.assertGreater(len(self.recorded_stop(proc)), 0)
        self.assertEqual(self.recorded_stop(proc), [])
        self.assertEqual(proc.returncode, -signal.SIGTERM)

    def test_start_refuses_group_keywords(self):
        """T2 (d): ValueError, and nothing started, for each keyword that would choose the group elsewhere."""
        for name, value in (("start_new_session", False), ("process_group", 0), ("preexec_fn", os.setpgrp)):
            with self.subTest(keyword=name), patch.object(vibe_process.subprocess, "Popen") as popen:
                with self.assertRaises(ValueError):
                    vibe_process.start(["/bin/sh", "-c", "exit 0"], **{name: value})
                popen.assert_not_called()


class RemoveTest(unittest.TestCase):
    """T2 (e) to (i): vibe_process.temp_folder and vibe_process.remove, and each guard of criterion 7."""

    def setUp(self):
        self.assertIsNotNone(vibe_process, "tests_contract/vibe_process.py is missing")

    def folder(self):
        """A folder of temp_folder(), removed at cleanup (remove() of a folder it already removed does nothing)."""
        path = vibe_process.temp_folder()
        self.addCleanup(vibe_process.remove, path)
        return path

    def read_only_tree(self, root):
        """`root/a/b/file`, `a` and `b` read-only (mode 0500) as Vibe 3.2.7 leaves its packages folders; returns b."""
        inner = root / "a" / "b"
        inner.mkdir(parents=True)
        (inner / "file").write_text("file", encoding="utf-8")
        os.chmod(inner, 0o500)
        os.chmod(root / "a", 0o500)
        return inner

    def test_temp_folder(self):
        """(e): a new folder of its own, mode 0700, right in the temporary folder."""
        first, second = self.folder(), self.folder()
        self.assertNotEqual(first, second)
        for path in (first, second):
            with self.subTest(folder=path.name):
                self.assertIsInstance(path, Path)
                self.assertEqual(os.path.dirname(path), tempfile.gettempdir())
                self.assertFalse(path.is_symlink())
                self.assertTrue(path.is_dir())
                self.assertEqual(mode(path), 0o700)
                self.assertEqual(os.listdir(path), [])

    def test_removes_read_only_folders(self):
        """(f): what shutil.rmtree(path, True) leaves (the control), remove() removes, and the path stays gone."""
        control = self.folder()
        self.read_only_tree(control)
        shutil.rmtree(control, True)  # the cleanup every contract test used before this review
        self.assertTrue((control / "a" / "b" / "file").exists())
        path = self.folder()
        self.read_only_tree(path)
        vibe_process.remove(path)
        self.assertFalse(os.path.lexists(path))
        vibe_process.remove(path)
        self.assertFalse(os.path.lexists(path))

    def test_links_are_not_followed(self):
        """(g): links to a folder and to a file outside, at the top and inside a read-only folder, go as links; what
        they point at keeps its content and its mode."""
        outside = self.folder()
        target = outside / "target"
        target.mkdir()
        (target / "kept").write_text("kept", encoding="utf-8")
        (outside / "file").write_text("file", encoding="utf-8")
        os.chmod(outside / "file", 0o400)
        os.chmod(target, 0o500)
        path = self.folder()
        inner = path / "a" / "b"
        inner.mkdir(parents=True)
        (path / "to-folder").symlink_to(target, target_is_directory=True)
        (inner / "to-folder").symlink_to(target, target_is_directory=True)
        (inner / "to-file").symlink_to(outside / "file")
        os.chmod(inner, 0o500)
        os.chmod(path / "a", 0o500)
        watched = [outside, target, target / "kept", outside / "file"]
        before = [mode(item) for item in watched]
        self.assertEqual([before[1], before[3]], [0o500, 0o400])
        vibe_process.remove(path)
        self.assertFalse(os.path.lexists(path))
        self.assertEqual([mode(item) for item in watched], before)
        self.assertEqual((target / "kept").read_text(encoding="utf-8"), "kept")
        self.assertEqual((outside / "file").read_text(encoding="utf-8"), "file")

    def test_refusals(self):
        """(h): ValueError, and nothing changed, for each path remove() must not touch."""
        probe = self.folder()
        inner = self.read_only_tree(probe)
        make = tempfile.mkdtemp  # deliberately not vibe_process.temp_folder
        other = Path(make())
        self.addCleanup(os.rmdir, other)
        gone = vibe_process.temp_folder()
        os.rmdir(gone)
        cases = ["", Path(""), b"", "relative/folder", Path("relative"), "/", Path("/"), str(Path.home()), Path.home(),
                 tempfile.gettempdir(), Path(tempfile.gettempdir()), other, str(other), probe / "a", inner, gone]
        self.assertEqual(len(cases), 16)
        with patch.object(vibe_process.shutil, "rmtree") as rmtree, patch.object(vibe_process.os, "fchmod") as fchmod:
            for case in cases:
                with self.subTest(path=str(case)), self.assertRaises(ValueError):
                    vibe_process.remove(case)
            with patch.object(vibe_process.os, "getpid", return_value=os.getpid() + 1):
                with self.subTest(caller="another process"), self.assertRaises(ValueError):
                    vibe_process.remove(probe)
        rmtree.assert_not_called()
        fchmod.assert_not_called()
        self.assertEqual([mode(probe / "a"), mode(inner)], [0o500, 0o500])
        self.assertTrue((inner / "file").exists())
        self.assertTrue(other.is_dir())

    def test_replaced(self):
        """(h): a folder of temp_folder() replaced by a link to another folder, or by another folder (the first one
        moved aside, so that its inode cannot be reused), is refused; the other folder keeps its content and mode."""
        outside = self.folder()
        (outside / "kept").write_text("kept", encoding="utf-8")
        os.chmod(outside, 0o500)
        path = vibe_process.temp_folder()
        os.rmdir(path)
        path.symlink_to(outside, target_is_directory=True)
        self.addCleanup(os.unlink, path)
        with self.assertRaises(ValueError):
            vibe_process.remove(path)
        self.assertTrue(path.is_symlink())
        self.assertEqual(mode(outside), 0o500)
        self.assertEqual((outside / "kept").read_text(encoding="utf-8"), "kept")
        moved = self.folder()
        aside = moved.with_name(moved.name + "-aside")
        os.rename(moved, aside)
        moved.mkdir()
        (moved / "new").write_text("new", encoding="utf-8")
        with self.assertRaises(ValueError):
            vibe_process.remove(moved)
        self.assertEqual((moved / "new").read_text(encoding="utf-8"), "new")
        os.unlink(moved / "new")
        os.rmdir(moved)
        os.rename(aside, moved)

    def test_fails_loudly(self):
        """(i): RuntimeError when the folder is still there after the removal, an error of the removal raised as
        it is, and RuntimeError when a removed folder exists again."""
        path = self.folder()
        self.read_only_tree(path)
        with patch.object(vibe_process.shutil, "rmtree"):
            with self.assertRaises(RuntimeError):
                vibe_process.remove(path)
        self.assertTrue(path.is_dir())
        with patch.object(vibe_process.shutil, "rmtree", side_effect=OSError("cannot remove")):
            with self.assertRaises(OSError):
                vibe_process.remove(path)
        self.assertTrue(path.is_dir())
        vibe_process.remove(path)
        self.assertFalse(os.path.lexists(path))
        path.mkdir()
        self.addCleanup(os.rmdir, path)
        with self.assertRaises(RuntimeError):
            vibe_process.remove(path)


class StopRemovesNothingLateTest(VibeContractCase):
    """T2 (a): the real launcher and wheel; after stop_vibe() and vibe_process.remove of the test folder, the folder
    is gone and nothing writes it again (Vibe's background worker is part of the launcher's group)."""

    def test_test_folder_stays_removed(self):
        for run in range(3):
            with self.subTest(run=run):
                self.open_session("text")
                answer, _, _ = self.complete(False)
                self.assertNotIn("error", answer)
                self.stop_vibe()
                folder = self.tmp
                vibe_process.remove(folder)
                time.sleep(LATE)
                self.assertFalse(os.path.lexists(folder))


class RepetitionCleanupTest(unittest.TestCase):
    """A repetition that fails, in a test that starts a launcher more than once, still has its own launcher group
    ended, and ended before its test folder is removed (first review pass)."""

    def test_failed_repetition_stops_its_launcher_before_its_folder_goes(self):
        self.assertIsNotNone(vibe_process, "tests_contract/vibe_process.py is missing")
        calls, seen = [], []
        real_stop, real_remove = vibe_process.stop, vibe_process.remove

        def stop(proc, *args, **kwargs):
            calls.append(("stop", proc.pid))
            return real_stop(proc, *args, **kwargs)

        def remove(path):
            calls.append(("remove", str(path)))
            return real_remove(path)

        class Repetitions(VibeContractCase):
            def runTest(inner):
                for run in range(2):
                    with inner.subTest(run=run):
                        inner.open_session("text")
                        seen.append((inner.proc, inner.tmp))
                        if run == 0:
                            inner.fail("forced failure of the first repetition")
                        inner.stop_vibe()
                        vibe_process.remove(inner.tmp)

        self.addCleanup(self.last_resort, seen)
        result = unittest.TestResult()
        with patch.object(vibe_process, "stop", side_effect=stop), \
                patch.object(vibe_process, "remove", side_effect=remove):
            Repetitions().run(result)
        self.assertEqual(len(seen), 2)
        self.assertEqual([test for test, _ in result.errors], [])
        self.assertEqual(len(result.failures), 1)
        for proc, folder in seen:
            with self.subTest(pid=proc.pid):
                self.assertIsNotNone(proc.returncode)
                self.assertIn(("stop", proc.pid), calls)
                self.assertIn(("remove", str(folder)), calls)
                self.assertLess(calls.index(("stop", proc.pid)), calls.index(("remove", str(folder))))
                self.assertFalse(os.path.lexists(folder))

    def last_resort(self, seen):
        """On a red run only: end a launcher left running, so that nothing outlives this test."""
        for proc, _ in seen:
            if proc.returncode is None:
                vibe_process.stop(proc)


class LauncherStartsTest(unittest.TestCase):
    """T3 and criterion 8: every launcher start goes through vibe_process.start, every stop through stop(), every
    test folder through temp_folder() and remove()."""

    def test_only_vibe_process_calls_popen(self):
        found = sorted(path.name for path in HERE.glob("*.py")
                       if POPEN_CALL in path.read_text(encoding="utf-8"))
        self.assertEqual(found, ["vibe_process.py"])
        self.assertIn("start_new_session=True", (HERE / "vibe_process.py").read_text(encoding="utf-8"))

    def test_each_launcher_start_and_stop(self):
        for name in LAUNCHER_FILES:
            with self.subTest(file=name):
                text = (HERE / name).read_text(encoding="utf-8")
                self.assertEqual(text.count("vibe_process.start("), 1)
        for name, call in (("test_contract_wire.py", "vibe_process.stop(proc)"),
                           ("test_contract_lifecycle.py", "vibe_process.stop(proc)"),
                           ("test_contract_usage.py", "vibe_process.stop(proc)")):
            with self.subTest(file=name):
                text = (HERE / name).read_text(encoding="utf-8")
                self.assertEqual(text.count("vibe_process.stop("), 1)
                self.assertIn(call, text)
                for gone in (".terminate()", ".kill()", ".send_signal("):
                    self.assertNotIn(gone, text)
        for name in CLEANUP_STARTS:
            with self.subTest(file=name):
                text = (HERE / name).read_text(encoding="utf-8")
                self.assertEqual(text.count("        self.addCleanup(self.stop_vibe, self.proc, self.reader)\n"), 1)
                self.assertNotIn("addCleanup(self.stop_vibe)", text)

    def test_each_test_folder_is_removed_by_remove(self):
        self.assertEqual(len(FOLDER_FILES), 9)
        for name in FOLDER_FILES:
            with self.subTest(file=name):
                text = (HERE / name).read_text(encoding="utf-8")
                self.assertEqual(text.count("\nimport vibe_process\n"), 1)
                self.assertEqual(text.count("        self.tmp = vibe_process.temp_folder()\n"
                                            "        self.addCleanup(vibe_process.remove, self.tmp)\n"), 1)
        found = {part: sorted(path.name for path in HERE.glob("*.py") if part in path.read_text(encoding="utf-8"))
                 for part in (MKDTEMP_CALL, RMTREE_CLEANUP)}
        self.assertEqual(found, {MKDTEMP_CALL: ["vibe_process.py"], RMTREE_CLEANUP: []})


class TextsTest(unittest.TestCase):
    """T4: the four texts of C4, and the two sentences of docs/reference.md on the nightly job (C2)."""

    def test_docstrings(self):
        wheel = ast.parse((ROOT / "tests_vibe" / "test_doctor_live_wheel.py").read_text(encoding="utf-8"))
        classes = [node for node in wheel.body if isinstance(node, ast.ClassDef) and node.name == "DoctorLiveWheelTest"]
        self.assertEqual(len(classes), 1)
        self.assertEqual(ast.get_docstring(classes[0], clean=False), WHEEL_DOCSTRING)
        self.assertEqual(module_docstring("tests_contract/test_contract_lifecycle.py"), LIFECYCLE_DOCSTRING)
        self.assertEqual(module_docstring("tests_contract/fake_mistral.py").split("\n")[0], FAKE_FIRST_LINE)
        self.assertEqual(module_docstring("tests_contract/test_contract_models.py"), MODELS_DOCSTRING)
        self.assertNotIn("2.24.5", module_docstring("tests_contract/fake_mistral.py"))

    def test_readme_nightly_sentences(self):
        text = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
        for sentence in NIGHTLY_SENTENCES:
            with self.subTest(sentence=sentence[:40]):
                self.assertEqual(text.count(sentence), 1)
        development = text.split("\n## Development\n", 1)[1]
        self.assertIn(" ".join(NIGHTLY_SENTENCES), development)


if __name__ == "__main__":
    unittest.main()
