"""The git calls the check needs, each batched over every path at once.

Paths cross every boundary as NUL-terminated bytes and are decoded with the file system encoding, so names
with spaces, newlines or any other byte survive the round trip.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

_REGULAR_FILE_MODES = frozenset({"100644", "100755"})


class GitError(Exception):
    """git is missing, or one of its commands failed; the message carries what it printed."""


@dataclass(frozen=True)
class IndexEntry:
    """A regular file in the index: its repository-relative path and the id of its staged blob."""

    path: str
    oid: str


class Git:
    """One repository, addressed from its top-level directory."""

    def __init__(self, top: Path, executable: str) -> None:
        self.top = top
        self._executable = executable

    @classmethod
    def discover(cls, cwd: Path) -> Git:
        """The repository `cwd` is inside."""
        executable = shutil.which("git")
        if executable is None:
            raise GitError("git is not on PATH")
        top = _run(executable, cwd, "rev-parse", "--show-toplevel").decode().removesuffix("\n")
        return cls(Path(top), executable)

    def staged_paths(self) -> list[str]:
        """Paths the next commit adds or changes; a deleted path has nothing staged to check."""
        output = self._run("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z")
        return _split(output)

    def index(self) -> dict[str, IndexEntry]:
        """Every merged regular file in the index, by path; symlinks, submodules and conflicts are left out."""
        entries: dict[str, IndexEntry] = {}
        for record in _split(self._run("ls-files", "--stage", "-z")):
            info, _, path = record.partition("\t")
            mode, oid, stage = info.split(" ")
            if mode in _REGULAR_FILE_MODES and stage == "0":
                entries[path] = IndexEntry(path=path, oid=oid)
        return entries

    def filters(self, paths: Iterable[str]) -> dict[str, str]:
        """The `filter` attribute of each path, as the staged `.gitattributes` files set it."""
        stdin = b"".join(os.fsencode(path) + b"\0" for path in paths)
        if not stdin:
            return {}
        fields = _split(self._run("check-attr", "--cached", "--stdin", "-z", "filter", stdin=stdin))
        return {fields[i]: fields[i + 2] for i in range(0, len(fields), 3)}

    def sizes(self, oids: Iterable[str]) -> dict[str, int]:
        """Each blob's size in bytes, read from its object header without loading the content."""
        stdin = "".join(f"{oid}\n" for oid in oids).encode()
        if not stdin:
            return {}
        sizes: dict[str, int] = {}
        for line in self._run("cat-file", "--batch-check=%(objectname) %(objectsize)", stdin=stdin).splitlines():
            oid, size = line.decode().split(" ")
            sizes[oid] = int(size)
        return sizes

    def blobs(self, oids: Iterable[str]) -> dict[str, bytes]:
        """Each blob's full content, all held in memory at once, so pass only blobs small enough to be pointers."""
        stdin = "".join(f"{oid}\n" for oid in oids).encode()
        if not stdin:
            return {}
        output = self._run("cat-file", "--batch", stdin=stdin)
        blobs: dict[str, bytes] = {}
        offset = 0
        while offset < len(output):
            header_end = output.index(b"\n", offset)
            oid, _, size = output[offset:header_end].decode().split(" ")
            start = header_end + 1
            blobs[oid] = output[start : start + int(size)]
            offset = start + int(size) + 1
        return blobs

    def _run(self, *args: str, stdin: bytes = b"") -> bytes:
        return _run(self._executable, self.top, *args, stdin=stdin)


def _run(executable: str, cwd: Path, *args: str, stdin: bytes = b"") -> bytes:
    completed = subprocess.run(  # noqa: S603  the arguments are fixed git options; paths go through stdin
        [executable, *args], cwd=cwd, input=stdin, capture_output=True, check=False
    )
    if completed.returncode != 0:
        message = completed.stderr.decode(errors="replace").strip()
        raise GitError(f"git {args[0]} failed: {message}")
    return completed.stdout


def _split(output: bytes) -> list[str]:
    return [os.fsdecode(field) for field in output.split(b"\0")[:-1]]
