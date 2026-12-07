"""Fail when changed raw-data files duplicate bytes already in the repository."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def changed_raw_files(repo: Path, base: str, head: str, raw_dir: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "diff", "--no-renames", "--name-only", "-z", "--diff-filter=ACM", base, head],
        cwd=repo,
        check=True,
        stdout=subprocess.PIPE,
    )
    raw_relative = raw_dir.resolve().relative_to(repo.resolve()).as_posix().rstrip("/") + "/"
    candidates = []
    for name in result.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if not name:
            continue
        normalized = name.replace("\\", "/")
        if normalized.startswith(raw_relative):
            path = repo / Path(name)
            if path.is_file():
                candidates.append(path)
    return candidates


def find_duplicates(raw_dir: Path, candidates: list[Path]) -> list[tuple[Path, Path, str]]:
    candidate_set = {path.resolve() for path in candidates}
    by_digest: dict[str, Path] = {}
    duplicates: list[tuple[Path, Path, str]] = []

    # Index the repository's existing files first, excluding each candidate path itself.
    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file() or path.resolve() in candidate_set:
            continue
        by_digest.setdefault(sha256(path), path)

    # Also catch byte-identical files added together in the same pull request.
    for path in sorted(candidates):
        digest = sha256(path)
        previous = by_digest.get(digest)
        if previous is not None:
            duplicates.append((path, previous, digest))
        else:
            by_digest[digest] = path
    return duplicates


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--base", required=True, help="Base commit SHA")
    parser.add_argument("--head", required=True, help="Pull request head SHA")
    args = parser.parse_args()

    repo = args.repo.resolve()
    raw_dir = (repo / args.raw_dir).resolve()
    if not raw_dir.is_dir():
        parser.error(f"raw data directory does not exist: {raw_dir}")

    candidates = changed_raw_files(repo, args.base, args.head, raw_dir)
    if not candidates:
        print("No changed raw-data files to check.")
        return 0

    duplicates = find_duplicates(raw_dir, candidates)
    if duplicates:
        print("Duplicate raw-data upload detected (SHA-256 byte match):", file=sys.stderr)
        for candidate, existing, digest in duplicates:
            print(f"  {candidate.relative_to(repo)} duplicates {existing.relative_to(repo)} ({digest})", file=sys.stderr)
        return 1

    print(f"Checked {len(candidates)} changed raw-data file(s); no byte-identical uploads found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
