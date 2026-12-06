"""The check itself: what is wrong with each staged file, if anything."""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING

from lfs_pointer_check.pointer import MAX_POINTER_SIZE, PointerError, parse_pointer

if TYPE_CHECKING:
    from collections.abc import Iterable

    from lfs_pointer_check.git import Git


@dataclass(frozen=True)
class Limits:
    """The optional size limits, in bytes: on the object an LFS pointer names, and on any other file."""

    max_lfs_size: int | None = None
    max_size: int | None = None


@dataclass(frozen=True)
class Finding:
    """One refused path, why, and the command that fixes it when there is one."""

    path: str
    problem: str
    fix: str | None = None

    def render(self) -> str:
        """The finding as the command prints it."""
        lines = f"{self.path}: {self.problem}"
        return lines if self.fix is None else f"{lines}\n  fix: {self.fix}"


def check(git: Git, paths: Iterable[str], limits: Limits) -> list[Finding]:
    """The findings for `paths`, repository-relative; a path with nothing staged is skipped."""
    index = git.index()
    entries = [index[path] for path in dict.fromkeys(paths) if path in index]
    filters = git.filters(entry.path for entry in entries)
    sizes = git.sizes({entry.oid for entry in entries})
    lfs = [entry for entry in entries if filters.get(entry.path) == "lfs"]
    blobs = git.blobs({entry.oid for entry in lfs if 0 < sizes[entry.oid] < MAX_POINTER_SIZE})
    findings: list[Finding] = []
    for entry in entries:
        size = sizes[entry.oid]
        if filters.get(entry.path) != "lfs":
            if limits.max_size is not None and size > limits.max_size:
                problem = f"{_over(size, '--max-size', limits.max_size)}; track it with Git LFS"
                findings.append(Finding(entry.path, problem))
            continue
        if size == 0:
            continue
        try:
            pointer = parse_pointer(blobs.get(entry.oid, b"")) if size < MAX_POINTER_SIZE else None
        except PointerError as error:
            findings.append(_raw(entry.path, f"staged blob is not a valid LFS pointer ({error})"))
            continue
        if pointer is None:
            findings.append(_raw(entry.path, f"staged as raw content ({format_size(size)}), not as an LFS pointer"))
        elif limits.max_lfs_size is not None and pointer.size > limits.max_lfs_size:
            problem = f"LFS object is {_over(pointer.size, '--max-lfs-size', limits.max_lfs_size)}"
            findings.append(Finding(entry.path, problem))
    return findings


def format_size(size: int) -> str:
    """`size` bytes in the largest binary unit that keeps it at 1 or more once rounded."""
    if size < 1024:  # noqa: PLR2004  the first binary unit
        return f"{size} B"
    value = size / 1024
    for unit in ("KiB", "MiB"):
        if round(value, 1) < 1024:  # noqa: PLR2004
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


def _over(size: int, option: str, limit: int) -> str:
    shown, limit_shown = format_size(size), format_size(limit)
    if shown == limit_shown:
        shown, limit_shown = f"{shown} ({size} B)", f"{limit_shown} ({limit} B)"
    return f"{shown}, over {option} {limit_shown}"


def _raw(path: str, problem: str) -> Finding:
    quoted = shlex.quote(path)
    fix = f"git lfs install && git rm --cached {quoted} && git add {quoted}"
    return Finding(path, f"{problem}, but .gitattributes sends it through Git LFS", fix)
