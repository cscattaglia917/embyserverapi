#!/usr/bin/env python3
"""Apply repeatable compatibility patches and generate pyproject.toml for embyclient.

This script runs 100% offline against the fetched `embyclient/` directory and `UPSTREAM.json`.
Patches applied:
  1. Normalize package version to PEP 440 (e.g., `4.9.1.90`, `4.11.0.28-Beta` -> `4.11.0.28b0`).
  2. Fix `urllib3 >= 2.0` incompatibility in `embyclient/rest.py` (removed `getheaders`/`getheader`).
  3. Allow raw `bytes` request bodies in `embyclient/rest.py` (needed for image/binary uploads).
  4. Add `embyauth` (`X-Emby-Token` header) support to `embyclient/configuration.py` alongside `apikeyauth`.
  5. Expose `__version__` and `__emby_sdk_ref__` on `embyclient`.
  6. Generate a clean `pyproject.toml` at repo root (replacing Emby.SDK's broken `setup.py`).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PYPROJECT_TEMPLATE = """[build-system]
requires = ["setuptools>=61.0", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "{project_name}"
version = "{package_version}"
description = "Python REST API client for Emby Media Server (packaged from MediaBrowser/Emby.SDK {sdk_ref})"
readme = "README.md"
requires-python = ">=3.8"
keywords = ["emby", "rest", "api", "client", "media", "server"]
classifiers = [
    "Intended Audience :: Developers",
    "Operating System :: OS Independent",
    "Programming Language :: Python :: 3",
    "Topic :: Internet :: WWW/HTTP",
    "Topic :: Multimedia",
    "Topic :: Multimedia :: Video",
]
dependencies = [
    "urllib3>=1.15",
    "six>=1.10",
    "certifi",
    "python-dateutil",
]

[project.urls]
Homepage = "https://github.com/cscattaglia917/embyserverapi"
Repository = "https://github.com/cscattaglia917/embyserverapi"
PyPI = "https://pypi.org/project/EmbyServerAPI/"
Upstream = "https://github.com/MediaBrowser/Emby.SDK"
Documentation = "https://dev.emby.media/"

[tool.setuptools.packages.find]
where = ["."]
include = ["embyclient*"]
exclude = ["tests*", "scripts*"]
"""


def to_pep440_version(raw_version: str, wrapper_rev: int | None = None) -> str:
    """Convert an Emby SDK version/tag string into a valid PEP 440 version.

    Examples:
        '4.9.1.90'         -> '4.9.1.90'
        '4.9.1.90 Release' -> '4.9.1.90'
        '4.9.0.34-Beta'    -> '4.9.0.34b0'
        '4.11.0.28 Beta'   -> '4.11.0.28b0'
    """
    cleaned = raw_version.strip().lstrip("vV")
    # Strip Emby's Version.txt channel suffix like "4.9.1.90 Release"
    cleaned = re.sub(r"\s+release$", "", cleaned, flags=re.IGNORECASE)

    # Handle Emby beta tags/versions like '4.9.0.34-Beta' or '4.11.0.28 Beta'
    beta_match = re.fullmatch(
        r"(\d+(?:\.\d+)*)(?:-|\s+)beta(?:\.?(\d+))?",
        cleaned,
        flags=re.IGNORECASE,
    )
    if beta_match:
        base = beta_match.group(1)
        beta_num = beta_match.group(2) or "0"
        version = f"{base}b{beta_num}"
    elif re.fullmatch(r"\d+(?:\.\d+)*", cleaned):
        version = cleaned
    else:
        raise ValueError(
            f"Cannot automatically convert '{raw_version}' to a PEP 440 version. "
            "Pass --package-version explicitly."
        )

    if wrapper_rev is not None:
        if wrapper_rev < 1:
            raise ValueError("--wrapper-rev must be >= 1")
        version = f"{version}.post{wrapper_rev}"

    return version


def normalize_legacy_package_imports(pkg_dir: Path) -> list[str]:
    """Rewrite illegal legacy 4.8.x `embyclient-python` / `EmbyClient.Python` imports."""
    rewritten_files = 0
    for py_file in pkg_dir.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        updated = (
            text.replace("embyclient-python.EmbyClient.Python", "embyclient.api")
            .replace("embyclient-python", "embyclient")
            .replace("EmbyClient.Python", "embyclient.api")
        )
        if updated != text:
            py_file.write_text(updated, encoding="utf-8")
            rewritten_files += 1

    if rewritten_files:
        return [f"legacy imports: normalized embyclient-python -> embyclient in {rewritten_files} files"]
    return []


def patch_rest_py(rest_path: Path) -> list[str]:
    """Patch urllib3 >= 2.0 header access and bytes body uploads in embyclient/rest.py."""
    content = rest_path.read_text(encoding="utf-8")
    applied: list[str] = []

    # 1. RESTResponse.getheaders / getheader compatibility with urllib3 1.x and 2.x
    old_getheaders = "return self.urllib3_response.getheaders()"
    new_getheaders = "return self.urllib3_response.headers"
    if old_getheaders in content:
        content = content.replace(old_getheaders, new_getheaders)
        applied.append("rest.py: RESTResponse.getheaders() -> .headers (urllib3 v2 compat)")
    elif new_getheaders not in content:
        raise RuntimeError("Expected RESTResponse.getheaders() pattern not found in rest.py")

    old_getheader = "return self.urllib3_response.getheader(name, default)"
    new_getheader = "return self.urllib3_response.headers.get(name, default)"
    if old_getheader in content:
        content = content.replace(old_getheader, new_getheader)
        applied.append("rest.py: RESTResponse.getheader() -> .headers.get() (urllib3 v2 compat)")
    elif new_getheader not in content:
        raise RuntimeError("Expected RESTResponse.getheader() pattern not found in rest.py")

    # 2. ApiException.__init__ safe headers access (works when _preload_content=False on urllib3 2.x)
    old_exc_headers = "self.headers = http_resp.getheaders()"
    new_exc_headers = (
        'self.headers = http_resp.getheaders() if hasattr(http_resp, "getheaders") else http_resp.headers'
    )
    if new_exc_headers in content:
        pass
    elif old_exc_headers in content:
        content = content.replace(old_exc_headers, new_exc_headers, 1)
        applied.append("rest.py: ApiException headers fallback for urllib3 v2")
    else:
        raise RuntimeError("Expected ApiException headers pattern not found in rest.py")

    # 3. Allow raw bytes bodies for binary/image uploads
    old_body_check = "elif isinstance(body, str):"
    new_body_check = "elif isinstance(body, (str, bytes)):"
    if old_body_check in content:
        content = content.replace(old_body_check, new_body_check)
        applied.append("rest.py: allow bytes bodies in POST/PUT/PATCH/DELETE requests")
    elif new_body_check not in content:
        raise RuntimeError("Expected isinstance(body, str) check not found in rest.py")

    rest_path.write_text(content, encoding="utf-8")
    return applied


def patch_configuration_py(config_path: Path) -> list[str]:
    """Add embyauth (X-Emby-Token header) support alongside apikeyauth."""
    content = config_path.read_text(encoding="utf-8")
    applied: list[str] = []

    if "'embyauth':" in content or '"embyauth":' in content:
        return applied

    target = """        return {
            'apikeyauth':
                {
                    'type': 'api_key',
                    'in': 'query',
                    'key': 'api_key',
                    'value': self.get_api_key_with_prefix('api_key')
                },
        }"""

    replacement = """        return {
            'apikeyauth':
                {
                    'type': 'api_key',
                    'in': 'query',
                    'key': 'api_key',
                    'value': self.get_api_key_with_prefix('api_key')
                },
            'embyauth':
                {
                    'type': 'api_key',
                    'in': 'header',
                    'key': 'X-Emby-Token',
                    'value': (
                        self.get_api_key_with_prefix('X-Emby-Token')
                        or self.get_api_key_with_prefix('access_token')
                    )
                },
        }"""

    # Normalize CRLF -> LF for reliable matching while preserving file cleanly
    normalized = content.replace("\r\n", "\n")
    if target not in normalized:
        raise RuntimeError("Expected auth_settings() block not found in configuration.py")

    normalized = normalized.replace(target, replacement, 1)
    config_path.write_text(normalized, encoding="utf-8")
    applied.append("configuration.py: added embyauth (X-Emby-Token header) auth setting")
    return applied


def patch_api_client_py(api_client_path: Path) -> list[str]:
    """Ensure api_client.py handles urllib3 >= 2.0 responses when _preload_content=False."""
    content = api_client_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    applied: list[str] = []

    old_line = "                    response_data.getheaders())"
    new_line = (
        '                    response_data.getheaders() '
        'if hasattr(response_data, "getheaders") else response_data.headers)'
    )
    if new_line in content:
        pass
    elif old_line in content:
        content = content.replace(old_line, new_line, 1)
        api_client_path.write_text(content, encoding="utf-8")
        applied.append("api_client.py: urllib3 v2 headers fallback when _preload_content=False")
    else:
        raise RuntimeError("Expected response_data.getheaders() pattern not found in api_client.py")

    return applied


def patch_init_py(init_path: Path, package_version: str, sdk_ref: str) -> list[str]:
    """Expose __version__ and __emby_sdk_ref__ in embyclient/__init__.py."""
    content = init_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    marker = "# --- embyclient package version metadata ---"
    metadata_block = (
        f"\n{marker}\n"
        f'__version__ = "{package_version}"\n'
        f'__emby_sdk_ref__ = "{sdk_ref}"\n'
    )

    if marker in content:
        content = content.split(marker, 1)[0].rstrip() + "\n" + metadata_block
    else:
        content = content.rstrip() + "\n" + metadata_block

    init_path.write_text(content, encoding="utf-8")
    return [f"__init__.py: set __version__={package_version!r}, __emby_sdk_ref__={sdk_ref!r}"]


def patch_client(
    repo_root: Path,
    package_version: str | None = None,
    wrapper_rev: int | None = None,
    project_name: str = "EmbyServerAPI",
) -> str:
    pkg_dir = repo_root / "embyclient"
    upstream_file = repo_root / "UPSTREAM.json"
    if not pkg_dir.is_dir():
        raise FileNotFoundError(f"Missing '{pkg_dir}'. Run scripts/fetch_sdk.py first.")
    if not upstream_file.is_file():
        raise FileNotFoundError(f"Missing '{upstream_file}'. Run scripts/fetch_sdk.py first.")

    upstream = json.loads(upstream_file.read_text(encoding="utf-8"))
    sdk_ref = upstream["sdk_ref"]
    raw_version = upstream.get("upstream_version") or sdk_ref

    final_version = (
        package_version.strip()
        if package_version
        else to_pep440_version(raw_version, wrapper_rev=wrapper_rev)
    )

    applied: list[str] = []
    applied.extend(normalize_legacy_package_imports(pkg_dir))
    applied.extend(patch_rest_py(pkg_dir / "rest.py"))
    applied.extend(patch_api_client_py(pkg_dir / "api_client.py"))
    applied.extend(patch_configuration_py(pkg_dir / "configuration.py"))
    applied.extend(patch_init_py(pkg_dir / "__init__.py", final_version, sdk_ref))

    pyproject_content = PYPROJECT_TEMPLATE.format(
        project_name=project_name,
        package_version=final_version,
        sdk_ref=sdk_ref,
    )
    (repo_root / "pyproject.toml").write_text(pyproject_content, encoding="utf-8")
    applied.append(f"pyproject.toml: wrote name={project_name!r}, version={final_version!r}")

    upstream["package_name"] = project_name
    upstream["package_version"] = final_version
    upstream_file.write_text(json.dumps(upstream, indent=2) + "\n", encoding="utf-8")

    for note in applied:
        print(f"  [patch] {note}")
    return final_version


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch fetched Emby.SDK Python client and generate pyproject.toml."
    )
    parser.add_argument(
        "--package-version",
        default=None,
        help="Explicit PEP 440 package version override (defaults to normalized UPSTREAM.json version).",
    )
    parser.add_argument(
        "--wrapper-rev",
        type=int,
        default=None,
        help="Optional post-release revision number for wrapper fixes (e.g., 1 -> .post1).",
    )
    parser.add_argument(
        "--project-name",
        default="EmbyServerAPI",
        help="Distribution name in pyproject.toml (default: EmbyServerAPI).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    args = parser.parse_args()

    try:
        version = patch_client(
            args.repo_root.resolve(),
            package_version=args.package_version,
            wrapper_rev=args.wrapper_rev,
            project_name=args.project_name,
        )
        print(f"Patched embyclient successfully -> version {version}")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
