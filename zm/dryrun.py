"""A safety net for --dry-run: no file changes and no direct commands.

`core.run` already skips commands, but much of the program touches files or
calls subprocess itself. Blocking those primitives covers every code path,
including ones added later.
"""
from __future__ import annotations

import builtins
import io
import os
import shutil
import subprocess
import tempfile

_saved: list = []
_tmp = ""

OS_CALLS = ("remove", "unlink", "rmdir", "rename", "replace", "symlink", "link",
            "mkdir", "makedirs", "chmod", "chown")
SHUTIL_CALLS = ("rmtree", "copy", "copy2", "copyfile", "copytree", "move")
QUIET = ("mkdir", "makedirs", "chmod", "chown")


def _scratch(path) -> bool:
    """Temporary files are ours to use."""
    if isinstance(path, int):
        return True
    full = os.path.abspath(os.fsdecode(path))
    return full in (os.devnull, _tmp) or full.startswith(_tmp + os.sep)


def _patch(owner, name, value):
    _saved.append((owner, name, getattr(owner, name)))
    setattr(owner, name, value)


def _guarded(name, real, takes_two):
    def guard(*args, **kwargs):
        # For two-path calls the second argument is what gets created.
        target = args[1] if takes_two and len(args) > 1 else (args[0] if args else None)
        if target is not None and _scratch(target):
            return real(*args, **kwargs)
        if name not in QUIET:
            print(f"  [dry-run] Skipped {name}: {os.fsdecode(target) if target else ''}")
        return None
    return guard


def install():
    """Turn the guard on. Safe to call twice."""
    global _tmp
    if _saved:
        return
    # Looked up before patching: the lookup itself writes a probe file.
    _tmp = tempfile.gettempdir()
    real_open = builtins.open

    def guarded_open(file, mode="r", *args, **kwargs):
        if not set(mode) & set("wax+") or _scratch(file):
            return real_open(file, mode, *args, **kwargs)
        print(f"  [dry-run] Skipped write: {os.fsdecode(file)}")
        return io.BytesIO() if "b" in mode else io.StringIO()

    def guarded_run(command, *args, **kwargs):
        empty = "" if kwargs.get("text") or kwargs.get("encoding") else b""
        return subprocess.CompletedProcess(command, 0, empty, empty)

    _patch(builtins, "open", guarded_open)
    _patch(io, "open", guarded_open)
    _patch(subprocess, "run", guarded_run)
    for name in OS_CALLS:
        if hasattr(os, name):
            _patch(os, name, _guarded(name, getattr(os, name), name in ("rename", "replace", "symlink", "link")))
    for name in SHUTIL_CALLS:
        _patch(shutil, name, _guarded(name, getattr(shutil, name), name.startswith(("copy", "move"))))


def uninstall():
    while _saved:
        owner, name, value = _saved.pop()
        setattr(owner, name, value)
