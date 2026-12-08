"""Reading and writing the factory's markdown and JSON files."""

import os
import re
import time
from pathlib import Path


def atomic_write(path, text, durable=False):
    """Write `text` so a reader sees the old file or the new one, never half of it.
    `durable` also waits until the bytes are on the disk, so a power cut or a crash right
    after can't leave an empty file: for the files nothing can rebuild (job.json, settings)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        if durable:
            f.flush()
            os.fsync(f.fileno())
    for attempt in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: another process has the file open for a moment
            if attempt == 19:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def read(path):
    return Path(path).read_text(encoding="utf-8", errors="replace")


def first_line(path):
    path = Path(path)
    if not path.exists():
        return None
    return read(path).lstrip("﻿").split("\n", 1)[0].strip()


def header(path):
    """KEY: value lines at the top of a file, up to the first blank line."""
    fields = {}
    for line in read(path).lstrip("﻿").splitlines():
        if not line.strip():
            break
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip().upper()] = value.strip()
    return fields


def section(path, heading):
    """Body of a `## heading` section, or None."""
    m = re.search(rf"^## {re.escape(heading)}[ \t]*\r?\n(.*?)(?=^## |\Z)", read(path), re.M | re.S)
    return m.group(1).strip() if m else None


def summary_bullets(path):
    body = section(path, "Summary") or ""
    return [line.lstrip("-* ").strip() for line in body.splitlines() if line.strip().startswith(("-", "*"))]


def body_after_first_line(path):
    return read(path).split("\n", 1)[1].strip() if "\n" in read(path) else ""


def body_after_header(path):
    """Everything after the header block (the first blank line)."""
    parts = re.split(r"\r?\n\s*\r?\n", read(path), maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def quote(text):
    return "\n".join("> " + line for line in ((text or "").strip() or "(empty)").splitlines())
