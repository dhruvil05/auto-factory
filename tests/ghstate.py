"""The fake gh's state file, safe to use from several processes at once.

A runner's threads and a test's own commands call the fake gh side by side.
Each call reads the whole file and writes it back, so without a lock two calls
can lose each other's change, or one can read a half-written file.
"""

import contextlib
import json
import os
import time

STALE = 10   # seconds; a call takes far less, so an older lock was left by a process that was killed


@contextlib.contextmanager
def locked(path):
    lock = str(path) + ".lock"
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except OSError:   # held by another call (Windows may also refuse while the file is being removed)
            try:
                if time.time() - os.path.getmtime(lock) > STALE:
                    os.unlink(lock)
                    continue
            except OSError:
                pass
            time.sleep(0.01)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.unlink(lock)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write(path, state):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    for _ in range(200):   # Windows refuses to replace a file another process has open for reading
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.01)
    os.replace(tmp, path)
