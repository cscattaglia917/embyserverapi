# EmbyServerAPI

A lightweight, repeatable build framework that packages the official Python REST API client from [`MediaBrowser/Emby.SDK`](https://github.com/MediaBrowser/Emby.SDK) (`SampleCode/RestApi/Python`) into installable **`EmbyServerAPI`** packages (providing `import embyclient`) for Emby Server **4.9.x**, **4.10.x**, and newer versions.

> **Why this exists:** The separate `embyclient` PyPI package stopped updating at `4.9.0.33` after Emby moved the SDK client directory from `SampleCode/RestApi/Clients/Python` to `SampleCode/RestApi/Python`. This project publishes up-to-date builds under `EmbyServerAPI` on PyPI (and GitHub Releases) as a drop-in replacement providing `import embyclient`.

> **Upgrading from `EmbyServerAPI 3.x`?** Version `4.x` switches from the legacy Swagger Codegen client (`import embyapi`) to Emby's official SDK client (`import embyclient`). Do not install `EmbyServerAPI>=4.0` alongside the older `embyclient` PyPI package in the same virtualenv since both provide the `embyclient` import namespace.

## Patches Applied Automatically
Every build via `scripts/patch_client.py` applies these repeatable fixes:
1. **Valid packaging (`pyproject.toml`):** Replaces upstream `setup.py` (which has a `NameError: name 'setup' is not defined` bug) with a clean `pyproject.toml` that only packages `embyclient*`.
2. **`urllib3 >= 2.0` compatibility:** Fixes removed `getheaders()` / `getheader()` calls in `embyclient/rest.py` and `embyclient/api_client.py` (works on both `urllib3` 1.x and 2.x).
3. **Binary (`bytes`) uploads:** Allows raw `bytes` payloads in `embyclient/rest.py` for image/binary endpoints.
4. **Header token auth (`embyauth`):** Adds `X-Emby-Token` header support in `embyclient/configuration.py` alongside the default `api_key` query parameter.
5. **Version introspection:** Exposes `embyclient.__version__` and `embyclient.__emby_sdk_ref__`, and records exact upstream provenance in `UPSTREAM.json`.

---

## Installation

### Option A: From PyPI (Recommended)
```bash
pip install EmbyServerAPI
# Or pin a specific Emby Server version:
pip install EmbyServerAPI==4.10.2.0
# Or install the latest Emby Server beta pre-release:
pip install --pre EmbyServerAPI
```

### Option B: From a GitHub Release Wheel
```bash
pip install https://github.com/cscattaglia917/embyserverapi/releases/download/v4.9.1.90/embyserverapi-4.9.1.90-py3-none-any.whl
```

### Option C: Directly from a Git Tag
```bash
pip install "EmbyServerAPI @ git+https://github.com/cscattaglia917/embyserverapi.git@v4.9.1.90"
```

---

## Quick Usage

```python
import embyclient
from embyclient.rest import ApiException

configuration = embyclient.Configuration()
configuration.host = "http://your-emby-server:8096/emby"

# Option 1: API key query parameter (standard)
configuration.api_key["api_key"] = "YOUR_API_KEY"

# Option 2: Header token auth (optional)
# configuration.api_key["X-Emby-Token"] = "YOUR_TOKEN"

client = embyclient.ApiClient(configuration)
system_api = embyclient.SystemServiceApi(client)

try:
    info = system_api.get_system_info()
    print(info.server_name, info.version)
except ApiException as e:
    print(f"Emby API error: {e}")
```

---

## Building & Releasing Newer Emby Versions (4.9.x, 4.10.x, Beta)

For full instructions on releasing new versions, backfilling older versions, shipping beta/wrapper-fix releases, and troubleshooting, see **[MAINTAINING.md](MAINTAINING.md)**.

### Locally (One Command)
```bash
# Fetch, patch, test, and build a wheel for any MediaBrowser/Emby.SDK tag:
./build.sh 4.9.1.90
./build.sh 4.9.5.0
./build.sh 4.10.2.0
./build.sh 4.11.0.28-Beta   # Normalized to PEP 440: 4.11.0.28b0
```

Then commit and push an annotated tag matching the PEP 440 version in `UPSTREAM.json`:
```bash
git add embyclient pyproject.toml UPSTREAM.json
git commit -m "Sync EmbyServerAPI 4.10.2.0 from Emby.SDK 4.10.2.0"
git tag -a v4.10.2.0 -m "EmbyServerAPI 4.10.2.0 (Emby.SDK 4.10.2.0)"
git push origin HEAD v4.10.2.0
```
Pushing any `v*` tag automatically triggers `.github/workflows/release.yml` to run tests, build the wheel/sdist, publish a GitHub Release, and publish to PyPI.

### Via GitHub Actions (Zero Local Setup)
Go to **Actions → Build and Release EmbyServerAPI → Run workflow**, enter any `MediaBrowser/Emby.SDK` tag (e.g., `4.9.5.0` or `4.10.2.0`), and click **Run workflow**.

### One-Time PyPI Trusted Publishing Setup
No PyPI API tokens are needed—`.github/workflows/release.yml` uses OIDC Trusted Publishing:
1. On **PyPI** (`https://pypi.org/manage/project/embyserverapi/settings/publishing/`), add a new GitHub publisher:
   * **Owner:** `cscattaglia917`
   * **Repository name:** `embyserverapi`
   * **Workflow name:** `release.yml`
   * **Environment name:** `pypi`
2. On **GitHub** (`Settings → Environments`), create an environment named `pypi` (optionally add yourself as a required reviewer if you want manual approval before PyPI uploads).

### Versioning Convention (PEP 440)
| Emby.SDK Tag | Package Version | Git Tag |
|---|---|---|
| `4.9.1.90` | `4.9.1.90` | `v4.9.1.90` |
| `4.9.5.0` | `4.9.5.0` | `v4.9.5.0` |
| `4.10.2.0` | `4.10.2.0` | `v4.10.2.0` |
| `4.11.0.28-Beta` | `4.11.0.28b0` | `v4.11.0.28b0` |
| Wrapper-only bugfix on `4.9.1.90` (`--wrapper-rev 1`) | `4.9.1.90.post1` | `v4.9.1.90.post1` |
