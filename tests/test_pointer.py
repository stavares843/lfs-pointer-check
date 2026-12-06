from __future__ import annotations

import pytest

from lfs_pointer_check.pointer import LEGACY_VERSION, Pointer, PointerError, parse_pointer

OID = "sha256:" + "4d7a214614ab2935c943f9e0ff69d22eadbb8f32b1258daaa5e2ca24d17e2393"
VALID = f"version https://git-lfs.github.com/spec/v1\noid {OID}\nsize 12345\n"


def test_a_well_formed_pointer_is_read() -> None:
    assert parse_pointer(VALID.encode()) == Pointer(oid=OID, size=12345)


def test_the_legacy_version_url_is_read() -> None:
    assert parse_pointer(VALID.replace("https://git-lfs.github.com/spec/v1", LEGACY_VERSION).encode()).size == 12345


def test_keys_the_spec_does_not_name_are_kept_when_sorted() -> None:
    text = f"version https://git-lfs.github.com/spec/v1\next-0-foo sha256:{'a' * 64}\noid {OID}\nsize 1\n"
    assert parse_pointer(text.encode()).size == 1


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "empty"),
        (VALID.removesuffix("\n"), "newline"),
        (VALID.replace("\n", "\r\n"), "line 1"),
        (VALID.replace("oid ", "oid  "), "line 2"),
        (VALID.replace("size ", "Size "), "line 3"),
        (f"oid {OID}\nversion https://git-lfs.github.com/spec/v1\nsize 1\n", "first key"),
        (VALID.replace("spec/v1", "spec/v2"), "unknown version"),
        (f"version https://git-lfs.github.com/spec/v1\nsize 1\noid {OID}\n", "sorted"),
        (VALID + "size 1\n", "sorted"),
        (VALID.replace(OID, OID.upper().replace("SHA256", "sha256")), "oid"),
        (VALID.replace(OID, OID[:-1]), "oid"),
        (VALID.replace("sha256:", "sha1:"), "oid"),
        ("version https://git-lfs.github.com/spec/v1\nsize 1\n", "oid"),
        (VALID.replace("12345", "012345"), "size"),
        (VALID.replace("12345", "-1"), "size"),
        (f"version https://git-lfs.github.com/spec/v1\noid {OID}\n", "size"),
        ("just some text\n", "first key"),
    ],
)
def test_a_malformed_pointer_names_the_rule_it_breaks(text: str, reason: str) -> None:
    with pytest.raises(PointerError, match=reason):
        parse_pointer(text.encode())


def test_bytes_that_are_not_utf8_are_refused() -> None:
    with pytest.raises(PointerError, match="UTF-8"):
        parse_pointer(b"\xff\xfe\x00binary")


def test_a_pointer_of_1024_bytes_or_more_is_refused() -> None:
    text = VALID.replace("size 12345\n", "size 12345\nzzz " + "x" * 1024 + "\n")
    with pytest.raises(PointerError, match="under 1024"):
        parse_pointer(text.encode())
