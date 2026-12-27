#!/usr/bin/env bash
set -euo pipefail

# Build embyclient directly from a MediaBrowser/Emby.SDK tag or branch.
#
# Usage:
#   ./build.sh 4.9.1.90
#   ./build.sh 4.10.2.0
#   ./build.sh 4.11.0.28-Beta
#   ./build.sh --patch-only          # Skip git fetch; re-patch, test, and build existing embyclient/

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PATCH_ONLY=false
SDK_REF=""
EXTRA_PATCH_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --patch-only)
      PATCH_ONLY=true
      shift
      ;;
    --package-version|--wrapper-rev|--project-name)
      EXTRA_PATCH_ARGS+=("$1" "$2")
      shift 2
      ;;
    -h|--help)
      echo "Usage: ./build.sh <emby-sdk-ref> [--package-version VER] [--wrapper-rev N] [--project-name NAME]"
      echo "       ./build.sh --patch-only [options]"
      exit 0
      ;;
    *)
      if [[ -z "$SDK_REF" ]]; then
        SDK_REF="$1"
        shift
      else
        echo "Unexpected argument: $1" >&2
        exit 1
      fi
      ;;
  esac
done

if [[ "$PATCH_ONLY" == "false" ]]; then
  if [[ -z "$SDK_REF" ]]; then
    echo "Error: provide an Emby.SDK tag/branch (e.g., ./build.sh 4.9.1.90) or --patch-only" >&2
    exit 1
  fi
  python3 scripts/fetch_sdk.py "$SDK_REF"
fi

python3 scripts/patch_client.py "${EXTRA_PATCH_ARGS[@]}"

echo "Running smoke tests..."
python3 -m unittest discover -s tests -v

echo "Building wheel and sdist..."
rm -rf dist build ./*.egg-info
if python3 -c "import build" 2>/dev/null; then
  python3 -m build
else
  python3 -m pip wheel --no-deps --no-build-isolation -w dist .
fi

echo "Done! Artifacts in dist/:"
ls -lh dist/
