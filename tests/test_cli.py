from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

from lfs_pointer_check.cli import parse_size
from tests.conftest import GIT, Repo, pointer_for

if TYPE_CHECKING:
    from pathlib import Path


RAW = os.urandom(4096)


def test_raw_content_in_an_lfs_path_is_refused_with_the_fix(repo: Repo) -> None:
    repo.track()
    repo.stage("video.bin", RAW)
    result = repo.check()
    assert result.code == 1
    assert result.out == (
        "video.bin: staged as raw content (4.0 KiB), not as an LFS pointer, but .gitattributes sends it through"
        " Git LFS\n"
        "  fix: git lfs install && git rm --cached video.bin && git add video.bin\n"
        "lfs-pointer-check: 1 file refused\n"
    )


def test_a_valid_pointer_passes(repo: Repo) -> None:
    repo.track()
    repo.stage("video.bin", pointer_for(RAW))
    assert repo.check().code == 0


def test_a_small_raw_file_is_refused_as_a_malformed_pointer(repo: Repo) -> None:
    repo.track()
    repo.stage("small.bin", b"hello\n")
    result = repo.check("small.bin")
    assert result.code == 1
    assert "small.bin: staged blob is not a valid LFS pointer (line 1 is not `key value`)" in result.out


def test_an_empty_file_passes_since_lfs_leaves_it_as_is(repo: Repo) -> None:
    repo.track()
    repo.stage("empty.bin", b"")
    assert repo.check().code == 0


def test_raw_content_outside_lfs_passes(repo: Repo) -> None:
    repo.track()
    repo.stage("notes.txt", RAW)
    assert repo.check().code == 0


def test_names_with_spaces_and_unicode_are_checked_and_quoted(repo: Repo) -> None:
    repo.track()
    name = "clips/ação final é.bin"
    repo.stage(name, RAW)
    result = repo.check(name)
    assert result.code == 1
    assert f"{name}: staged as raw content" in result.out
    assert f"git rm --cached '{name}' && git add '{name}'" in result.out


def test_a_name_with_a_newline_is_checked(repo: Repo) -> None:
    repo.track()
    repo.stage("two\nlines.bin", RAW)
    result = repo.check()
    assert result.code == 1
    assert "two\nlines.bin: staged as raw content" in result.out


def test_every_finding_in_a_batch_is_reported(repo: Repo) -> None:
    repo.track()
    for number in range(50):
        repo.write(f"raw {number}.bin", RAW + bytes([number]))
        repo.write(f"ok {number}.bin", pointer_for(RAW + bytes([number])))
    repo.git("add", "--all")
    result = repo.check()
    assert result.code == 1
    assert result.out.endswith("lfs-pointer-check: 50 files refused\n")
    assert "ok " not in result.out


def test_an_attribute_added_after_the_file_catches_its_rename(repo: Repo) -> None:
    repo.stage("assets/model.bin", RAW)
    repo.commit()
    repo.track()
    repo.git("mv", "assets/model.bin", "assets/renamed model.bin")
    result = repo.check()
    assert result.code == 1
    assert "assets/renamed model.bin: staged as raw content" in result.out


def test_renaming_a_pointer_passes(repo: Repo) -> None:
    repo.track()
    repo.stage("a.bin", pointer_for(RAW))
    repo.commit()
    repo.git("mv", "a.bin", "b c.bin")
    assert repo.check().code == 0
    assert repo.check("b c.bin").code == 0


def test_a_deleted_file_is_skipped(repo: Repo) -> None:
    repo.stage("old.bin", RAW)
    repo.commit()
    repo.track()
    repo.git("rm", "--quiet", "old.bin")
    assert repo.check().code == 0
    assert repo.check("old.bin").code == 0


def test_an_unmerged_path_is_skipped(repo: Repo) -> None:
    repo.track()
    repo.stage("clash.bin", RAW)
    repo.commit()
    repo.git("switch", "--quiet", "--create", "other")
    repo.stage("clash.bin", RAW + b"other")
    repo.commit()
    repo.git("switch", "--quiet", "main")
    repo.stage("clash.bin", RAW + b"main")
    repo.commit()
    merge = subprocess.run([GIT, "merge", "--quiet", "other"], cwd=repo.root, capture_output=True, check=False)
    assert merge.returncode == 1
    assert repo.git("ls-files", "--unmerged", "clash.bin")
    assert repo.check().code == 0
    assert repo.check("--all").code == 0
    assert repo.check("clash.bin").code == 0


def test_the_staged_attributes_decide_not_the_working_tree(repo: Repo) -> None:
    repo.stage("video.bin", RAW)
    repo.write(".gitattributes", b"*.bin filter=lfs\n")
    assert repo.check().code == 0
    repo.git("add", ".gitattributes")
    assert repo.check().code == 1


def test_the_staged_blob_is_read_not_the_working_tree(repo: Repo) -> None:
    repo.track()
    repo.stage("video.bin", RAW)
    repo.write("video.bin", pointer_for(RAW))
    assert repo.check("video.bin").code == 1


def test_only_staged_changes_are_checked_by_default(repo: Repo) -> None:
    repo.stage("committed.bin", RAW)
    repo.commit()
    repo.track()
    repo.stage("readme.txt", b"hi\n")
    assert repo.check().code == 0
    result = repo.check("--all")
    assert result.code == 1
    assert "committed.bin" in result.out


def test_paths_are_read_from_a_subdirectory(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.track()
    repo.stage("sub/dir/video.bin", RAW)
    monkeypatch.chdir(repo.root / "sub")
    result = repo.check("dir/video.bin")
    assert result.code == 1
    assert result.out.startswith("sub/dir/video.bin: ")


def test_an_lfs_object_over_the_limit_is_refused(repo: Repo) -> None:
    repo.track()
    repo.stage("big.bin", pointer_for(b"x" * (3 * 1024 * 1024)))
    assert repo.check("--max-lfs-size", "4M").code == 0
    result = repo.check("--max-lfs-size", "2M")
    assert result.code == 1
    assert "big.bin: LFS object is 3.0 MiB, over --max-lfs-size 2.0 MiB\n" in result.out


def test_an_lfs_object_at_the_limit_passes_and_one_byte_over_is_refused(repo: Repo) -> None:
    repo.track()
    repo.stage("at.bin", pointer_for(b"x" * 2048))
    assert repo.check("--max-lfs-size", "2048").code == 0
    repo.stage("at.bin", pointer_for(b"x" * 2049))
    result = repo.check("--max-lfs-size", "2048")
    assert result.code == 1
    assert "at.bin: LFS object is" in result.out


def test_a_file_outside_lfs_over_the_limit_is_refused(repo: Repo) -> None:
    repo.track()
    repo.stage("data.csv", RAW)
    repo.stage("video.bin", pointer_for(RAW * 1000))
    assert repo.check("--max-size", "4K").code == 0
    result = repo.check("--max-size", "1K")
    assert result.code == 1
    assert "data.csv: 4.0 KiB, over --max-size 1.0 KiB; track it with Git LFS\n" in result.out
    assert "video.bin" not in result.out


def test_a_size_that_rounds_to_the_limit_shows_exact_bytes(repo: Repo) -> None:
    repo.track()
    repo.stage("data.csv", b"x" * (1024**2 + 1))
    repo.stage("video.bin", pointer_for(b"x" * (1024**2 + 1)))
    result = repo.check("--max-size", "1M", "--max-lfs-size", "1M")
    assert result.code == 1
    assert "data.csv: 1.0 MiB (1048577 B), over --max-size 1.0 MiB (1048576 B);" in result.out
    assert "video.bin: LFS object is 1.0 MiB (1048577 B), over --max-lfs-size 1.0 MiB (1048576 B)\n" in result.out


def test_it_runs_without_git_lfs_on_path(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(GIT)
    monkeypatch.setenv("PATH", str(bin_dir))
    assert shutil.which("git-lfs") is None
    repo.track()
    repo.stage("video.bin", RAW)
    assert repo.check().code == 1


@pytest.mark.skipif(shutil.which("git-lfs") is None, reason="git-lfs is not installed")
def test_a_file_git_lfs_cleaned_passes(repo: Repo) -> None:
    repo.git("lfs", "install", "--local")
    repo.track()
    repo.stage("video.bin", RAW)
    assert repo.git("cat-file", "-p", ":video.bin").startswith("version https://git-lfs.github.com/spec/v1\n")
    assert repo.check().code == 0


def test_outside_a_repository_it_exits_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    result = Repo(tmp_path).check()
    assert result.code == 2
    assert result.err.startswith("lfs-pointer-check: git rev-parse failed: ")


def test_a_path_outside_the_repository_exits_2(repo: Repo) -> None:
    result = repo.check("../elsewhere.bin")
    assert result.code == 2
    assert "outside the repository" in result.err


@pytest.mark.parametrize(
    ("text", "size"),
    [("2048", 2048), ("500K", 500 * 1024), ("10m", 10 * 1024**2), ("1GiB", 1024**3), ("3 MB", 3 * 1024**2)],
)
def test_sizes_are_read_in_binary_units(text: str, size: int) -> None:
    assert parse_size(text) == size


def test_an_unreadable_size_exits_2(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        repo.check("--max-size", "lots")
    assert exited.value.code == 2
    assert "is not a size" in capsys.readouterr().err


def test_the_console_script_is_installed(repo: Repo) -> None:
    script = shutil.which("lfs-pointer-check")
    assert script is not None
    repo.track()
    repo.stage("video.bin", RAW)
    completed = subprocess.run([script], cwd=repo.root, capture_output=True, text=True, check=False)
    assert completed.returncode == 1
    assert "video.bin: staged as raw content" in completed.stdout
