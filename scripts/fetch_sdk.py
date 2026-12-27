#!/usr/bin/env python3
"""Fetch the pre-generated Python REST client from MediaBrowser/Emby.SDK.

Supports both the current SDK path (`SampleCode/RestApi/Python`, 4.9.0.34+)
and the legacy path (`SampleCode/RestApi/Clients/Python`, <= 4.9.0.33).

Usage:
    python3 scripts/fetch_sdk.py 4.9.1.90
    python3 scripts/fetch_sdk.py 4.10.2.0 --dest embyclient
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SDK_REPO_URL = "https://github.com/MediaBrowser/Emby.SDK.git"
CANDIDATE_PYTHON_PATHS = (
    "SampleCode/RestApi/Python",
    "SampleCode/RestApi/Clients/Python",
)


def run_git(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def fetch_sdk_python_client(
    ref: str,
    repo_root: Path,
    sdk_url: str = SDK_REPO_URL,
) -> dict[str, str]:
    """Sparse-checkout the Python client from MediaBrowser/Emby.SDK at `ref`."""
    with tempfile.TemporaryDirectory(prefix="emby-sdk-") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        clone_dir = tmp_dir / "Emby.SDK"

        print(f"Fetching MediaBrowser/Emby.SDK at ref '{ref}'...")
        run_git(
            [
                "clone",
                "--depth",
                "1",
                "--filter=blob:none",
                "--no-checkout",
                "--branch",
                ref,
                sdk_url,
                str(clone_dir),
            ]
        )

        run_git(
            [
                "sparse-checkout",
                "set",
                "--no-cone",
                "/Version.txt",
                "/SampleCode/RestApi/Python",
                "/SampleCode/RestApi/Clients/Python",
            ],
            cwd=clone_dir,
        )
        run_git(["checkout", "HEAD"], cwd=clone_dir)

        commit_sha = run_git(["rev-parse", "HEAD"], cwd=clone_dir)

        source_root: Path | None = None
        matched_rel_path: str | None = None
        for rel_path in CANDIDATE_PYTHON_PATHS:
            candidate = clone_dir / rel_path
            if candidate.is_dir():
                source_root = candidate
                matched_rel_path = rel_path
                break

        if source_root is None or matched_rel_path is None:
            raise FileNotFoundError(
                f"Could not find Python client directory in Emby.SDK@{ref}. "
                f"Checked: {', '.join(CANDIDATE_PYTHON_PATHS)}"
            )

        pkg_src: Path | None = None
        for pkg_name in ("embyclient", "embyclient-python", "emby_client"):
            candidate_pkg = source_root / pkg_name
            if candidate_pkg.is_dir():
                pkg_src = candidate_pkg
                break

        if pkg_src is None:
            raise FileNotFoundError(
                f"Could not find 'embyclient' package directory inside {matched_rel_path}"
            )

        # Read upstream version from Version.txt if present
        upstream_version = ref
        for version_file in (source_root / "Version.txt", clone_dir / "Version.txt"):
            if version_file.is_file():
                text = version_file.read_text(encoding="utf-8-sig").strip()
                if text:
                    upstream_version = text
                    break

        dest_pkg = repo_root / "embyclient"
        if dest_pkg.exists():
            shutil.rmtree(dest_pkg)
        shutil.copytree(pkg_src, dest_pkg)

        # Normalize legacy 4.8.x SDK layout (`embyclient-python/EmbyClient/Python` + `EmbyClient.Python/__init__.py`)
        legacy_api_dir = dest_pkg / "EmbyClient" / "Python"
        legacy_api_init_dir = dest_pkg / "EmbyClient.Python"
        if legacy_api_dir.is_dir() and not (dest_pkg / "api").exists():
            shutil.move(str(legacy_api_dir), str(dest_pkg / "api"))
            if legacy_api_init_dir.is_dir():
                init_src = legacy_api_init_dir / "__init__.py"
                if init_src.is_file() and not (dest_pkg / "api" / "__init__.py").exists():
                    shutil.copy2(init_src, dest_pkg / "api" / "__init__.py")
                shutil.rmtree(legacy_api_init_dir)
            legacy_parent = dest_pkg / "EmbyClient"
            if legacy_parent.is_dir():
                shutil.rmtree(legacy_parent)

        metadata = {
            "source_repo": sdk_url,
            "sdk_ref": ref,
            "sdk_commit": commit_sha,
            "sdk_path": matched_rel_path,
            "upstream_version": upstream_version,
            "source_package_dir": pkg_src.name,
        }
        (repo_root / "UPSTREAM.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )

        print(
            f"Copied {matched_rel_path}/{pkg_src.name} -> {dest_pkg} "
            f"(upstream version: {upstream_version}, commit: {commit_sha[:12]})"
        )
        return metadata


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch the pre-generated Python client from MediaBrowser/Emby.SDK."
    )
    parser.add_argument(
        "ref",
        help="Git tag or branch in MediaBrowser/Emby.SDK (e.g., 4.9.1.90, 4.9.5.0, 4.10.2.0, master, beta).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory (defaults to parent of scripts/).",
    )
    parser.add_argument(
        "--sdk-url",
        default=SDK_REPO_URL,
        help=f"Git URL of Emby.SDK (default: {SDK_REPO_URL}).",
    )
    args = parser.parse_args()

    try:
        fetch_sdk_python_client(args.ref, args.repo_root.resolve(), sdk_url=args.sdk_url)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
