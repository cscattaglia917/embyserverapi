#!/usr/bin/env python3
"""Discover new MediaBrowser/Emby.SDK tags not yet tagged in this repository.

Queries upstream tags via `git ls-remote --tags` (no GitHub API rate limits),
converts them to PEP 440 versions and `v<version>` Git tags, filters out tags
already present locally or below the configured version floors, and outputs a
JSON array sorted in ascending version order.

Usage:
    python3 scripts/find_new_tags.py
    python3 scripts/find_new_tags.py --min-stable 4.10.2.0 --min-beta 4.11.0.1-Beta --max-count 5
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from patch_client import to_pep440_version

SDK_REPO_URL = "https://github.com/MediaBrowser/Emby.SDK.git"

TAG_PATTERN = re.compile(
    r"^(\d+(?:\.\d+)*)(?:-(beta)(?:\.?(\d+))?)?$",
    flags=re.IGNORECASE,
)


def parse_sdk_tag(tag: str) -> tuple[tuple[int, ...], int, int] | None:
    """Parse an Emby.SDK tag into a sortable key: (numeric_parts, is_stable, beta_num).

    Stable releases sort after betas with the same numeric prefix (is_stable=1 > 0).
    Returns None for non-version tags (e.g. 'SDK_0').
    """
    match = TAG_PATTERN.fullmatch(tag.strip())
    if not match:
        return None
    nums = tuple(int(part) for part in match.group(1).split("."))
    is_beta = match.group(2) is not None
    beta_num = int(match.group(3) or "0") if is_beta else 0
    return (nums, 0 if is_beta else 1, beta_num)


def is_beta_tag(tag: str) -> bool:
    parsed = parse_sdk_tag(tag)
    return parsed is not None and parsed[1] == 0


def list_upstream_tags(sdk_url: str = SDK_REPO_URL) -> list[str]:
    result = subprocess.run(
        ["git", "ls-remote", "--tags", "--refs", sdk_url],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    tags: list[str] = []
    for line in result.stdout.splitlines():
        if "\trefs/tags/" in line:
            tags.append(line.split("\trefs/tags/", 1)[1].strip())
    return tags


def list_local_tags(repo_root: Path) -> set[str]:
    result = subprocess.run(
        ["git", "tag", "-l"],
        cwd=str(repo_root),
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def find_missing_targets(
    upstream_tags: list[str],
    existing_tags: set[str],
    min_stable: str = "4.10.2.0",
    min_beta: str = "4.11.0.1-Beta",
    include_betas: bool = True,
    max_count: int = 5,
) -> list[dict[str, object]]:
    """Return sorted release target dicts for upstream tags not yet tagged locally."""
    min_stable_key = parse_sdk_tag(min_stable)
    if min_stable_key is None:
        raise ValueError(f"Invalid --min-stable version: {min_stable!r}")

    min_beta_key = parse_sdk_tag(min_beta)
    if min_beta_key is None:
        raise ValueError(f"Invalid --min-beta version: {min_beta!r}")

    candidates: list[tuple[tuple[tuple[int, ...], int, int], dict[str, object]]] = []
    seen_git_tags: set[str] = set()

    for sdk_ref in upstream_tags:
        key = parse_sdk_tag(sdk_ref)
        if key is None:
            continue

        beta = key[1] == 0
        if beta:
            if not include_betas or key < min_beta_key:
                continue
        else:
            if key < min_stable_key:
                continue

        pkg_version = to_pep440_version(sdk_ref)
        git_tag = f"v{pkg_version}"
        if git_tag in existing_tags or git_tag in seen_git_tags:
            continue

        seen_git_tags.add(git_tag)
        candidates.append(
            (
                key,
                {
                    "mode": "sync",
                    "sdk_ref": sdk_ref,
                    "pkg_version": pkg_version,
                    "git_tag": git_tag,
                    "is_prerelease": beta,
                    "target_branch": "beta" if beta else "master",
                    "wrapper_rev": "",
                },
            )
        )

    # Sort ascending by version so commits to master/beta advance chronologically
    candidates.sort(key=lambda item: item[0])
    targets = [item[1] for item in candidates]
    if max_count > 0:
        targets = targets[:max_count]
    return targets


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Find new MediaBrowser/Emby.SDK tags not yet tagged in this repository."
    )
    parser.add_argument(
        "--sdk-url",
        default=SDK_REPO_URL,
        help=f"Upstream Emby.SDK git URL (default: {SDK_REPO_URL}).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    parser.add_argument(
        "--min-stable",
        default="4.10.2.0",
        help="Ignore stable tags older than this version (default: 4.10.2.0).",
    )
    parser.add_argument(
        "--min-beta",
        default="4.11.0.1-Beta",
        help="Ignore beta tags older than this version (default: 4.11.0.1-Beta).",
    )
    parser.add_argument(
        "--no-betas",
        action="store_true",
        help="Exclude beta/pre-release tags.",
    )
    parser.add_argument(
        "--max-count",
        type=int,
        default=5,
        help="Maximum number of targets to emit per run (0 = unlimited, default: 5).",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Print compact single-line JSON (handy for GITHUB_OUTPUT).",
    )
    args = parser.parse_args()

    try:
        upstream = list_upstream_tags(args.sdk_url)
        existing = list_local_tags(args.repo_root.resolve())
        targets = find_missing_targets(
            upstream,
            existing,
            min_stable=args.min_stable,
            min_beta=args.min_beta,
            include_betas=not args.no_betas,
            max_count=args.max_count,
        )
        if args.compact:
            print(json.dumps(targets, separators=(",", ":")))
        else:
            print(json.dumps(targets, indent=2))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
