# lfs-pointer-check

A pre-commit hook that refuses files `.gitattributes` sends through Git LFS but that were staged as raw
content instead of an LFS pointer.

![Terminal animation of lfs-pointer-check running](https://raw.githubusercontent.com/stavares843/lfs-pointer-check/main/docs/lfs-pointer-check.gif)

## The problem

A path marked `filter=lfs` in `.gitattributes` is meant to reach the repository as a small pointer file,
with the real content stored on the LFS server. Git only writes the pointer when the LFS filter runs, and
there are common ways for it not to:

- **git-lfs is not installed**, or `git lfs install` was never run, so git has no `lfs` filter to call and
  stages the file as it is.
- **`.gitattributes` was edited after the files were added.** Files already in the index keep their raw
  content; a later rename or edit does not convert them either.

Either way the full binary lands in history, where every clone downloads it forever. `lfs-pointer-check`
looks at what is actually staged and refuses it before the commit is made.

## Install

With [pre-commit](https://pre-commit.com), in `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/stavares843/lfs-pointer-check
    rev: v0.1.0
    hooks:
      - id: lfs-pointer-check
        # args: [--max-lfs-size, 100M, --max-size, 1M]
```

As a plain command, Python 3.12 or later:

```sh
pipx install lfs-pointer-check
# or, without installing
uvx lfs-pointer-check
```

## Usage

```sh
lfs-pointer-check                      # the staged changes
lfs-pointer-check --all                # every file in the index
lfs-pointer-check video.mp4 data.bin   # the named files, as pre-commit passes them
```

| Option | Meaning |
| --- | --- |
| `--all` | Check every file in the index, not only the staged changes. |
| `--max-lfs-size SIZE` | Refuse an LFS object larger than `SIZE`, read from its pointer's `size` line. |
| `--max-size SIZE` | Refuse a file outside LFS larger than `SIZE`. |

`SIZE` is bytes, or a number with `K`, `M` or `G` (also `KB`, `KiB` and so on). The units are binary:
`1M` is 1,048,576 bytes.

It exits 0 when every file passes, 1 when it refused at least one, and 2 when the command line cannot be
read or a git command failed.

## Example output

```text
$ git add "assets/intro video.bin" small.bin data.csv
$ lfs-pointer-check --max-size 1M
assets/intro video.bin: staged as raw content (2.0 MiB), not as an LFS pointer, but .gitattributes sends it through Git LFS
  fix: git lfs install && git rm --cached 'assets/intro video.bin' && git add 'assets/intro video.bin'
data.csv: 3.0 MiB, over --max-size 1.0 MiB; track it with Git LFS
small.bin: staged blob is not a valid LFS pointer (line 1 is not `key value`), but .gitattributes sends it through Git LFS
  fix: git lfs install && git rm --cached small.bin && git add small.bin
lfs-pointer-check: 3 files refused
```

## What counts as a pointer

A staged blob in a `filter=lfs` path passes when it follows
[the pointer format in the Git LFS specification](https://github.com/git-lfs/git-lfs/blob/main/docs/spec.md#the-pointer):

- UTF-8 text under 1024 bytes, every line `key value` ending in a single `\n`, with one space between them.
- Keys use only `a-z`, `0-9`, `.` and `-`; the first is `version`, the rest are sorted with none repeated.
- `version` is `https://git-lfs.github.com/spec/v1` (or the pre-release `https://hawser.github.com/spec/v1`,
  which Git LFS still reads).
- `oid sha256:` followed by 64 lower case hex digits, and `size` in bytes with no leading zeros.
- Keys the specification does not name, such as extension lines, are allowed.

An empty file passes too, since Git LFS leaves empty files as they are.

## How it works

For the paths it checks, it runs four batched git commands, whatever the number of files:

1. `git ls-files --stage -z` for the id of each staged blob,
2. `git check-attr --cached --stdin -z filter` for each path's filter, as the staged `.gitattributes` set it,
3. `git cat-file --batch-check` for each blob's size, and
4. `git cat-file --batch` for the content of the LFS blobs small enough to be pointers.

Paths travel NUL-separated, so names with spaces, newlines or any Unicode are handled. It reads the index,
not the working tree, and it never needs git-lfs itself.

## Limits

- It checks the index only. A raw file already in history is not found; `git lfs migrate import` is the
  tool for rewriting that.
- Only the `filter` attribute decides whether a path belongs to LFS. Symlinks, submodules and unmerged
  paths are skipped.
- It does not check that the object a pointer names was pushed to, or exists on, an LFS server.
- `--max-size` applies to the staged blob as git stores it, so a file outside LFS with its own clean
  filter is measured after that filter.

## Development

```sh
uv sync
uv run ruff check && uv run ruff format --check && uv run pyright && uv run pytest
```

## License

MIT
