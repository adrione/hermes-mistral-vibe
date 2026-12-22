"""Start a launcher in a process group of its own, stop that whole group, and remove the test's folder (contract
tests only).

Vibe 3.2.7 starts a background worker in the launcher's process group, and that worker outlives the launcher by
about half a second: a test that signals the launcher alone and removes its folders at once finds them written
again. `start` makes each launcher the leader of a new session, so its process group id is its pid; `stop` ends the
whole group and returns only once the group is empty.

Signals go only to the group of a process `start` made in this process, and a real signal (anything but the
existence check, signal 0) only while that process is an unreaped child: until it is reaped its pid, which is the
group id, cannot be given to another process.

Vibe 3.2.7 also makes some folders of its home read-only (mode 0500), which `shutil.rmtree(path, True)` cannot empty
and silently leaves in place. `temp_folder` makes a test's folder in the temporary folder; `remove` makes every folder
under it writable again, without following any symbolic link, then removes it, and raises if it is still there.
Standard library only.
"""
import errno
import os
import select
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import weakref
from pathlib import Path

POLL = 0.05
FORBIDDEN = ("start_new_session", "process_group", "preexec_fn")
OPEN_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_STARTED = weakref.WeakKeyDictionary()
_STOPPED = weakref.WeakSet()  # processes whose group stop() has seen empty
_FOLDERS = {}  # path -> (st_dev, st_ino, pid of the maker) while the folder is there; None once remove() removed it


def start(argv, **kwargs):
    """`subprocess.Popen(argv, start_new_session=True, **kwargs)`, recorded as started here."""
    for name in FORBIDDEN:
        if name in kwargs:
            raise ValueError(f"vibe_process.start chooses the process group itself: {name} is not accepted")
    proc = subprocess.Popen(argv, start_new_session=True, **kwargs)
    _STARTED[proc] = (proc.pid, os.getpid())
    return proc


def stop(proc, grace=2.0, settle=5.0):
    """End the whole process group of `proc`, a process `start` made, and wait until no process is left in it.

    SIGTERM to the group; once the leader has exited (left unreaped), or after `grace` seconds with SIGKILL to the
    group first, SIGKILL to the group for whatever is left in it; then the leader is reaped. A leader the caller has
    already reaped gets no signal at all. Last, the group is checked with signal 0 every POLL seconds until it is
    gone, for at most `settle` seconds, else RuntimeError("process group did not end"). Once a stop() has seen the
    group empty, a later stop() of the same process returns at once and sends nothing.
    """
    try:
        recorded = _STARTED.get(proc)
    except TypeError:  # not an object start() could have recorded
        recorded = None
    if recorded is None or recorded != (proc.pid, os.getpid()):
        raise RuntimeError("vibe_process.stop only stops a process that vibe_process.start made in this process")
    if proc in _STOPPED:
        return
    group = proc.pid  # the pid of a child start() made: never 0, 1 or this process's own group
    if proc.stdin is not None:
        try:
            proc.stdin.close()
        except OSError:
            pass
    if proc.returncode is None:
        _signal_group(group, signal.SIGTERM)
        if not _exited(group, grace):
            _signal_group(group, signal.SIGKILL)
            if not _exited(group, settle):
                raise RuntimeError("process did not end after SIGKILL")
        _signal_group(group, signal.SIGKILL)
        proc.wait()
    end = time.monotonic() + settle
    while _group_exists(group):
        if time.monotonic() >= end:
            raise RuntimeError("process group did not end")
        time.sleep(POLL)
    _STOPPED.add(proc)


def _signal_group(group, sig):
    """Send `sig` to the group. No member left (ProcessLookupError), or on macOS only exited members not yet reaped
    (PermissionError), means there is nothing left to signal."""
    try:
        os.killpg(group, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _group_exists(group):
    """Signal 0 to the group: False once no process is left in it. PermissionError (macOS: exited members not yet
    reaped) counts as still there."""
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _exited(pid, timeout):
    """True once the child `pid` has exited, within `timeout` seconds, without reaping it.

    `os.waitid` with WNOWAIT where Python has it (Linux; macOS from Python 3.13), else a kqueue NOTE_EXIT watch
    (macOS with Python 3.12): an exited child stays a zombie, so its pid stays reserved for it.
    """
    if hasattr(os, "waitid"):
        end = time.monotonic() + timeout
        while os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
            if time.monotonic() >= end:
                return False
            time.sleep(POLL)
        return True
    queue = select.kqueue()
    try:
        watch = select.kevent(pid, filter=select.KQ_FILTER_PROC, flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                              fflags=select.KQ_NOTE_EXIT)
        events = queue.control([watch], 1, timeout)
    finally:
        queue.close()
    if not events:
        return False
    event = events[0]
    if event.flags & select.KQ_EV_ERROR:
        if event.data == errno.ESRCH:  # an exited, unreaped child can no longer be watched: it has exited
            return True
        raise OSError(event.data, os.strerror(event.data))
    return bool(event.fflags & select.KQ_NOTE_EXIT)


def temp_folder():
    """A new folder in the temporary folder (`tempfile.mkdtemp()`), recorded as made here: the only kind of folder
    `remove` removes."""
    path = tempfile.mkdtemp()
    info = os.lstat(path)
    _FOLDERS[path] = (info.st_dev, info.st_ino, os.getpid())
    return Path(path)


def remove(path):
    """Remove a folder `temp_folder` made in this process, once its processes are stopped (`stop`).

    The owner gets read, write and search permission on the folder and on every folder below it, each opened with
    O_NOFOLLOW from its parent: a symbolic link is never followed, it is removed as a link and its target keeps its
    content and mode. Then `shutil.rmtree(path)`, which raises on any failure, and RuntimeError if `path` is still
    there afterwards.

    Refused with ValueError before anything changes: an empty or relative path, the root, the home folder, the
    temporary folder itself, a path `temp_folder` did not make in this process, and a folder that is no longer the one
    it made (replaced, or turned into a link). A second call for a folder already removed does nothing, unless the
    path exists again: RuntimeError.
    """
    text = os.fspath(path)
    if not isinstance(text, str) or not text:
        raise ValueError("vibe_process.remove refuses an empty path")
    if not os.path.isabs(text):
        raise ValueError(f"vibe_process.remove refuses a relative path: {text}")
    text = os.path.normpath(text)
    for other in ("/", os.path.expanduser("~"), tempfile.gettempdir()):
        if text == os.path.normpath(other) or os.path.realpath(text) == os.path.realpath(other):
            raise ValueError(f"vibe_process.remove refuses the root, the home folder and the temporary folder: {text}")
    if text not in _FOLDERS:
        raise ValueError(f"vibe_process.remove only removes a folder vibe_process.temp_folder made: {text}")
    record = _FOLDERS[text]
    if record is None:
        if os.path.lexists(text):
            raise RuntimeError(f"a removed folder exists again: {text}")
        return
    dev, ino, maker = record
    if maker != os.getpid():
        raise ValueError(f"vibe_process.remove only removes a folder made in this process: {text}")
    try:
        fd = os.open(text, OPEN_FOLDER)
    except OSError as exc:  # gone, or a link now (ELOOP, ENOTDIR)
        raise ValueError(f"no longer the folder vibe_process.temp_folder made: {text}") from exc
    try:
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) != (dev, ino):
            raise ValueError(f"no longer the folder vibe_process.temp_folder made: {text}")
        _make_writable(fd, info)
    finally:
        os.close(fd)
    shutil.rmtree(text)
    if os.path.lexists(text):
        raise RuntimeError(f"folder still there after its removal: {text}")
    _FOLDERS[text] = None


def _make_writable(fd, info):
    """Give the owner read, write and search permission on the folder open as `fd`, then on each folder below it,
    opened with O_NOFOLLOW relative to its parent (a link is not a folder here, and is never opened)."""
    os.fchmod(fd, stat.S_IMODE(info.st_mode) | stat.S_IRWXU)
    with os.scandir(fd) as entries:
        names = [entry.name for entry in entries if entry.is_dir(follow_symlinks=False)]
    for name in names:
        child = os.open(name, OPEN_FOLDER, dir_fd=fd)
        try:
            _make_writable(child, os.fstat(child))
        finally:
            os.close(child)
