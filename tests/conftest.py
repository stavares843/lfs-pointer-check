from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from lfs_pointer_check.cli import main

if TYPE_CHECKING:
    from pathlib import Path

GIT = shutil.which("git") or "git"


def pointer_for(content: bytes) -> bytes:
    oid = hashlib.sha256(content).hexdigest()
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {len(content)}\n".encode()


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str


@dataclass(frozen=True)
class Repo:
    root: Path

    def git(self, *args: str) -> str:
        return subprocess.run(
            [GIT, *args], cwd=self.root, check=True, capture_output=True, text=True, encoding="utf-8"
        ).stdout

    def write(self, path: str, content: bytes) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    def stage(self, path: str, content: bytes) -> None:
        self.write(path, content)
        self.git("add", "--", path)

    def track(self, pattern: str = "*.bin") -> None:
        self.stage(".gitattributes", f"{pattern} filter=lfs diff=lfs merge=lfs -text\n".encode())

    def commit(self, message: str = "commit") -> None:
        self.git("commit", "--quiet", "--message", message)

    def check(self, *args: str) -> Result:
        out, err = io.StringIO(), io.StringIO()
        code = main(list(args), out=out, err=err)
        return Result(code, out.getvalue(), err.getvalue())


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    """A fresh repository with no global or system git config, so no LFS filter is configured."""
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[user]\n\tname = Test\n\temail = test@example.com\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    root.mkdir()
    created = Repo(root.resolve())
    created.git("init", "--quiet", "--initial-branch=main")
    monkeypatch.chdir(created.root)
    return created
