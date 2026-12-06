r"""A Git LFS pointer file, read as the Git LFS specification defines it.

https://github.com/git-lfs/git-lfs/blob/main/docs/spec.md#the-pointer

The rules checked here, each quoted from that section:

- "Pointer files are text files which MUST contain only UTF-8 characters."
- "Each line MUST be of the format `{key} {value}\n` (trailing unix newline)."
- "Only a single space character between `{key}` and `{value}`."
- "Keys MUST only use the characters `[a-z] [0-9] . -`."
- "The first key is _always_ `version`."
- "Lines of key/value pairs MUST be sorted alphabetically in ascending order (with the exception of
  `version`, which is always first)."
- "Values MUST NOT contain return or newline characters."
- "Pointer files must be less than 1024 bytes in size, including any pointer extension lines."
- `oid` is `{hash-method}:{hash}`: "Currently, only `sha256` is supported. The hash is lower case hexadecimal."
- `size` is in bytes, and "there is exactly one valid encoding for a pointer file", so no leading zeros.

Keys the specification does not name are accepted, since "Tools that parse and regenerate pointer files MUST
preserve keys that they don't know or care about." Pointers written by the pre-release tool, with the
`hawser.github.com` version URL, are accepted too, because Git LFS still reads them.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass

VERSION = "https://git-lfs.github.com/spec/v1"
LEGACY_VERSION = "https://hawser.github.com/spec/v1"
MAX_POINTER_SIZE = 1024

_KEY = re.compile(r"[a-z0-9.-]+")
_OID = re.compile(r"sha256:[0-9a-f]{64}")
_SIZE_VALUE = re.compile(r"0|[1-9][0-9]*")


class PointerError(ValueError):
    """The bytes are not a well-formed pointer; the message says which rule they break."""


@dataclass(frozen=True)
class Pointer:
    """The object a pointer stands for: its `sha256:` id and its size in bytes."""

    oid: str
    size: int


def parse_pointer(data: bytes) -> Pointer:
    """The pointer `data` encodes, or `PointerError` naming the first rule it breaks."""
    if len(data) >= MAX_POINTER_SIZE:
        raise PointerError(f"{len(data)} bytes, and a pointer is under {MAX_POINTER_SIZE}")
    if not data:
        raise PointerError("empty")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise PointerError("not UTF-8 text") from None
    values = _parse_lines(text)
    oid = values.get("oid")
    if oid is None or not _OID.fullmatch(oid):
        raise PointerError("no `oid sha256:<64 lower case hex digits>` line")
    size = values.get("size")
    if size is None or not _SIZE_VALUE.fullmatch(size):
        raise PointerError("no `size <bytes>` line")
    return Pointer(oid=oid, size=int(size))


def _parse_lines(text: str) -> dict[str, str]:
    if not text.endswith("\n"):
        raise PointerError("the last line does not end with a newline")
    pairs = [_parse_line(number, line) for number, line in enumerate(text[:-1].split("\n"), start=1)]
    if pairs[0][0] != "version":
        raise PointerError("the first key is not `version`")
    if pairs[0][1] not in {VERSION, LEGACY_VERSION}:
        raise PointerError(f"unknown version {pairs[0][1]!r}")
    keys = [key for key, _ in pairs[1:]]
    for before, after in itertools.pairwise(keys):
        if before >= after:
            raise PointerError(f"key `{after}` comes after `{before}`, and keys are sorted with none repeated")
    return dict(pairs[1:])


def _parse_line(number: int, line: str) -> tuple[str, str]:
    key, space, value = line.partition(" ")
    if not space or not _KEY.fullmatch(key) or not value or value.startswith(" ") or "\r" in value:
        raise PointerError(f"line {number} is not `key value`")
    return key, value
