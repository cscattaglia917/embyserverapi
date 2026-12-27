# Maintainer's Guide

This guide documents how `EmbyServerAPI` is built, versioned, tagged, backfilled, and released from [`MediaBrowser/Emby.SDK`](https://github.com/MediaBrowser/Emby.SDK).

---

## 1. How the Build Pipeline Works

Instead of running Swagger/OpenAPI Codegen manually, this repo pulls Emby's official pre-generated Python client directly from `MediaBrowser/Emby.SDK` (`SampleCode/RestApi/Python`, with automatic fallback to the legacy `SampleCode/RestApi/Clients/Python` path for `<= 4.9.0.33`):

1. **`scripts/fetch_sdk.py <sdk_ref>`**
   * Sparse-clones `MediaBrowser/Emby.SDK` at the specified tag/branch.
   * Supports both the current layout (`SampleCode/RestApi/Python/embyclient`, `4.9.1.80+`) and the legacy 4.8.x layout (`SampleCode/RestApi/Clients/Python/embyclient-python/EmbyClient/Python`, normalized into `embyclient/api`). *(Note: upstream `Emby.SDK` omitted pre-generated Python clients on tags `4.9.0.34-Beta` through `4.9.1.70`, including `4.9.0.70`.)*
   * Deletes the existing `embyclient/` directory completely (preventing stale files from ever carrying over) and copies in the fresh upstream `embyclient/` package.
   * Writes upstream provenance (`sdk_ref`, `sdk_commit`, `sdk_path`, `upstream_version`) into `UPSTREAM.json`.
2. **`scripts/patch_client.py`** *(runs 100% offline & idempotently)*
   * Normalizes the upstream version into PEP 440 (e.g. `4.10.2.0 Release` → `4.10.2.0`, `4.11.0.28-Beta` → `4.11.0.28b0`).
   * Fixes `urllib3 >= 2.0` compatibility in `embyclient/rest.py` and `embyclient/api_client.py` (`getheaders()` / `getheader()` → `.headers`).
   * Enables raw `bytes` request bodies in `embyclient/rest.py`.
   * Adds `embyauth` (`X-Emby-Token` header) support to `embyclient/configuration.py` alongside `apikeyauth`.
   * Injects `embyclient.__version__` and `embyclient.__emby_sdk_ref__` into `embyclient/__init__.py`.
   * Generates a clean `pyproject.toml` packaging **only** `embyclient*` under distribution name `EmbyServerAPI`.
3. **`tests/test_smoke.py`**
   * Runs `unittest` smoke tests verifying imports, version metadata, auth settings, `urllib3 >= 2.0` header handling, `_preload_content=False`, and `bytes` uploads.
4. **`.github/workflows/release.yml`**
   * Runs tests on Python 3.12 + `urllib3 >= 2.0`, builds `.whl` and `.tar.gz`, verifies installation in a fresh venv, creates a GitHub Release with attached build artifacts, and publishes to PyPI via OIDC Trusted Publishing.

---

## 2. Versioning & Tagging Policy (PEP 440)

Package versions mirror the upstream `MediaBrowser/Emby.SDK` release tag, and Git tags use a `v` prefix matching the exact PEP 440 package version:

| Scenario | Upstream `Emby.SDK` Tag | Package Version (`pyproject.toml` / PyPI) | Git Tag |
|---|---|---|---|
| Stable release | `4.10.2.0` | `4.10.2.0` | `v4.10.2.0` |
| Backfilled older release | `4.8.11.0` | `4.8.11.0` | `v4.8.11.0` |
| Beta / pre-release | `4.11.0.28-Beta` | `4.11.0.28b0` | `v4.11.0.28b0` |
| Wrapper-only fix on an existing release | `4.10.2.0` (`--wrapper-rev 1`) | `4.10.2.0.post1` | `v4.10.2.0.post1` |

**Important PyPI rules:**
* PyPI sorts versions strictly by PEP 440, **not** by upload date—so backfilling `4.8.11.0` after `4.10.2.0` will never downgrade `pip install EmbyServerAPI`.
* Pre-releases (`4.11.0.28b0`) are ignored by `pip install EmbyServerAPI` unless the caller explicitly passes `--pre` or pins `EmbyServerAPI==4.11.0.28b0`.
* Once a version is uploaded to PyPI, it **cannot** be overwritten or re-uploaded even if deleted. If a build needs a wrapper fix after publishing, bump `--wrapper-rev 1` (`.post1`).

### Listing Available Upstream Emby.SDK Tags
```bash
git ls-remote --tags https://github.com/MediaBrowser/Emby.SDK.git | awk -F/ '{print $NF}' | grep -v '\^{}' | sort -V
```

---

## 3. Releasing a New Stable Version (Advancing `master`)

Always release newer stable versions in **ascending order** so `master` stays aligned with the latest stable Emby Server release.

### Method A: GitHub Actions UI (Recommended — zero local setup)
1. Open **Actions → Build and Release EmbyServerAPI → Run workflow** on branch `master`.
2. Fill in the inputs:
   * `sdk_ref`: target tag in `MediaBrowser/Emby.SDK` (e.g. `4.10.2.0`)
   * `wrapper_rev`: leave blank
   * `commit_to_branch`: **checked** (`true`)
   * `publish_release`: **checked** (`true`)
   * `publish_pypi`: **checked** (`true`)
3. Click **Run workflow**. When finished, run `git pull` locally if you want your local `master` updated.

### Method B: Local CLI
```bash
git checkout master
git pull origin master

./build.sh 4.10.2.0

git add embyclient pyproject.toml UPSTREAM.json
git commit -m "Sync EmbyServerAPI 4.10.2.0 from Emby.SDK 4.10.2.0"
git tag -a v4.10.2.0 -m "EmbyServerAPI 4.10.2.0 (Emby.SDK 4.10.2.0)"
git push origin master v4.10.2.0
```
Pushing `v4.10.2.0` triggers `.github/workflows/release.yml` automatically.

---

## 4. Backfilling Older Versions or Releasing Betas (Without Changing `master`)

When releasing an **older** version (e.g. `4.8.11.0` when `master` is already at `4.10.2.0`) or a **beta** (`4.11.0.28-Beta`), do **not** commit it onto `master`. Instead, tag a detached commit so `master` stays at the latest stable release.

### Method A: GitHub Actions UI
1. Open **Actions → Build and Release EmbyServerAPI → Run workflow** on `master`.
2. Set `sdk_ref` (e.g. `4.8.11.0` or `4.11.0.28-Beta`).
3. **Uncheck** `commit_to_branch` (`false`), keep `publish_release` and `publish_pypi` checked, and run.

### Method B: Local CLI
```bash
git checkout --detach master

./build.sh 4.8.11.0

git add embyclient pyproject.toml UPSTREAM.json
git commit -m "Release EmbyServerAPI 4.8.11.0 (Emby.SDK 4.8.11.0)"
git tag -a v4.8.11.0 -m "EmbyServerAPI 4.8.11.0 (Emby.SDK 4.8.11.0)"
git push origin v4.8.11.0

# Return cleanly to master (the tag keeps the commit reachable)
git checkout master
```

---

## 5. Shipping a Wrapper-Only Bugfix (`.postN`)

If you fix a bug in `scripts/patch_client.py` (or `pyproject.toml`) without changing the upstream Emby version:

1. Commit your script/test changes to `master`.
2. Re-patch and tag with `--wrapper-rev 1`:
   ```bash
   ./build.sh --patch-only --wrapper-rev 1
   git add embyclient pyproject.toml UPSTREAM.json
   git commit -m "Release EmbyServerAPI 4.10.2.0.post1"
   git tag -a v4.10.2.0.post1 -m "EmbyServerAPI 4.10.2.0.post1 (wrapper fix)"
   git push origin master v4.10.2.0.post1
   ```

---

## 6. Handling Upstream Patch Breakages

`scripts/patch_client.py` intentionally fails loudly with a `RuntimeError` if Emby changes the structure of `rest.py`, `api_client.py`, or `configuration.py` in a future SDK release (e.g. if Emby finally migrates to a newer generator that natively supports `urllib3 >= 2.0`).

If that happens:
1. Run `python3 scripts/fetch_sdk.py <new_ref>` locally.
2. Inspect the changed file in `embyclient/` to see whether the patch is still needed or just needs an updated match pattern.
3. Update `scripts/patch_client.py` (and `tests/test_smoke.py`), verify with `./build.sh --patch-only`, commit the fix to `master`, and then tag/release as normal.

---

## 7. Setup & Troubleshooting

### One-Time PyPI Trusted Publishing Setup
No PyPI API tokens are stored in GitHub Secrets. Instead, `.github/workflows/release.yml` authenticates via OIDC:
1. **PyPI:** `https://pypi.org/manage/project/embyserverapi/settings/publishing/` → add a GitHub Trusted Publisher:
   * **Owner:** `cscattaglia917`
   * **Repository:** `embyserverapi`
   * **Workflow:** `release.yml`
   * **Environment:** `pypi`
2. **GitHub:** `Settings → Environments` → ensure the `pypi` environment exists.
3. **GitHub Actions:** `Settings → Actions → General` → ensure Actions are enabled and workflow permissions allow read/write (or the workflow's `permissions:` block is permitted).

### Common Issues
* **`GH007: Your push would publish a private email address`:**
  Ensure your local git email is set to your GitHub noreply address:
  ```bash
  git config user.email "cscattaglia917@users.noreply.github.com"
  ```
  Avoid pushing new branches pointing directly at pre-2025 legacy commits that contain an old email address.
* **Workflow didn't trigger on a tag push:**
  Verify `.github/workflows/release.yml` exists on the repo's default branch (`master`) and that Actions are enabled in repo settings.
* **PyPI still shows the previous version right after a green run:**
  PyPI's main JSON/web cache can lag 30–60 seconds behind upload; check `https://pypi.org/project/EmbyServerAPI/<version>/` directly to confirm immediately.
