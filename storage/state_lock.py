# storage/state_lock.py — one cross-process lock for every shared
# JSON state file (generation budget, Coarena budget, post counter,
# format counter). Audit round 9: each counter locked only its own
# threads (or nothing), so N processes sharing a state file each
# granted ~the full cap. The mechanism is the same everywhere:
# an OS flock on a companion "<state>.lock" file, held across the
# whole read-modify-write, with atomic replace inside. flock is
# released by the OS when a process dies, so no stale-lock cleanup
# exists to get wrong; acquisition has a visible timeout instead
# of hanging silently (FIFO-hang class).
import fcntl
import os
import threading
import time
from contextlib import contextmanager

LOCK_TIMEOUT_SECONDS = 10.0

_registry_lock = threading.Lock()
_thread_locks = {}
_local = threading.local()


class StateLockTimeout(TimeoutError):
    """The state lock could not be acquired in time. Callers on a
    grant/publish path fail closed on this, never proceed unlocked."""


def _thread_lock_for(lock_path):
    with _registry_lock:
        lock = _thread_locks.get(lock_path)
        if lock is None:
            lock = threading.RLock()
            _thread_locks[lock_path] = lock
        return lock


@contextmanager
def state_lock(state_path, timeout=LOCK_TIMEOUT_SECONDS):
    """Hold the cross-process lock for `state_path`.

    Re-entrant within one thread (nested counter calls compose);
    other threads and other processes serialise. Raises
    StateLockTimeout after `timeout` seconds, OSError if the
    lockfile cannot be opened safely (symlink/FIFO/non-regular)."""
    lock_path = os.path.abspath(str(state_path)) + ".lock"
    depth = getattr(_local, "depths", None)
    if depth is None:
        depth = _local.depths = {}
    if depth.get(lock_path, 0) > 0:
        depth[lock_path] += 1
        try:
            yield
        finally:
            depth[lock_path] -= 1
        return
    thread_lock = _thread_lock_for(lock_path)
    if not thread_lock.acquire(timeout=timeout):
        raise StateLockTimeout(
            f"state lock busy (thread) for {state_path}")
    fd = None
    try:
        directory = os.path.dirname(lock_path)
        os.makedirs(directory, exist_ok=True)
        # O_NOFOLLOW: a planted symlink must not redirect the lock
        # onto an unrelated file; a FIFO lockfile would block open.
        fd = os.open(lock_path,
                     os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise StateLockTimeout(
                        f"state lock busy (process) for {state_path}")
                time.sleep(0.005)
        depth[lock_path] = 1
        try:
            yield
        finally:
            depth[lock_path] = 0
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        if fd is not None:
            os.close(fd)
        thread_lock.release()
