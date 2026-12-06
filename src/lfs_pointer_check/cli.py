"""The `lfs-pointer-check` command.

    lfs-pointer-check                      # the staged changes
    lfs-pointer-check --all                # every file in the index
    lfs-pointer-check video.mp4 data.bin   # the named files, as pre-commit passes them
    lfs-pointer-check --max-lfs-size 50M --max-size 1M

It exits 0 when every file passes, 1 when it refused at least one, and 2 for a command line it cannot read
or a git command that failed.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from lfs_pointer_check.check import Limits, check
from lfs_pointer_check.git import Git, GitError

if TYPE_CHECKING:
    from collections.abc import Sequence

_SIZE_ARGUMENT = re.compile(r"(\d+)\s*([KMG]?)(?:i?B)?", re.IGNORECASE)
_UNITS = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3}


def parse_size(text: str) -> int:
    """A size such as `500K`, `10M`, `1GiB` or `2048`, in bytes; the units are binary."""
    match = _SIZE_ARGUMENT.fullmatch(text.strip())
    if match is None:
        raise argparse.ArgumentTypeError(f"{text!r} is not a size such as 2048, 500K, 10M or 1G")
    return int(match[1]) * _UNITS[match[2].upper()]


def main(argv: Sequence[str] | None = None, out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int:
    """Run the command line; the return value is the exit status."""
    args = _parser().parse_args(argv)
    paths: list[str] = args.paths
    try:
        git = Git.discover(Path.cwd())
        if args.all:
            selected = list(git.index())
        elif paths:
            selected = [_repo_path(git.top, path) for path in paths]
        else:
            selected = git.staged_paths()
        findings = check(git, selected, Limits(max_lfs_size=args.max_lfs_size, max_size=args.max_size))
    except (GitError, ValueError) as error:
        print(f"lfs-pointer-check: {error}", file=err)
        return 2
    for finding in findings:
        print(finding.render(), file=out)
    if findings:
        noun = "file" if len(findings) == 1 else "files"
        print(f"lfs-pointer-check: {len(findings)} {noun} refused", file=out)
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lfs-pointer-check",
        description="Refuse staged files that .gitattributes sends through Git LFS but that are not LFS pointers.",
    )
    parser.add_argument("paths", nargs="*", help="files to check; the staged changes when none are named")
    parser.add_argument("--all", action="store_true", help="check every file in the index")
    parser.add_argument(
        "--max-lfs-size",
        type=parse_size,
        metavar="SIZE",
        help="refuse LFS objects larger than SIZE, read from the pointer",
    )
    parser.add_argument("--max-size", type=parse_size, metavar="SIZE", help="refuse files outside LFS larger than SIZE")
    return parser


def _repo_path(top: Path, path: str) -> str:
    absolute = Path(path).absolute()
    resolved = absolute.parent.resolve() / absolute.name
    try:
        return resolved.relative_to(top).as_posix()
    except ValueError:
        raise ValueError(f"{path} is outside the repository at {top}") from None
