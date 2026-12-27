"""Smoke tests for the packaged embyclient library and build patches."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import embyclient
from embyclient.rest import ApiException, RESTClientObject, RESTResponse
from find_new_tags import find_missing_targets, parse_sdk_tag
from patch_client import to_pep440_version


class _Urllib3V2ResponseStub:
    """Minimal stub mimicking urllib3 >= 2.0 HTTPResponse (no getheaders/getheader methods)."""

    def __init__(self, status=200, reason="OK", data=b"{}", headers=None):
        self.status = status
        self.reason = reason
        self.data = data
        self.headers = headers or {"Content-Type": "application/json", "X-Test": "ok"}


class TestEmbyClientSmoke(unittest.TestCase):
    def test_version_metadata_matches_upstream(self):
        upstream = json.loads((REPO_ROOT / "UPSTREAM.json").read_text(encoding="utf-8"))
        pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(upstream["package_name"], "EmbyServerAPI")
        self.assertIn('name = "EmbyServerAPI"', pyproject)
        self.assertEqual(embyclient.__version__, upstream["package_version"])
        self.assertEqual(embyclient.__emby_sdk_ref__, upstream["sdk_ref"])

    def test_core_services_instantiate(self):
        cfg = embyclient.Configuration()
        cfg.host = "http://localhost:8096/emby"
        cfg.api_key["api_key"] = "test-api-key"
        client = embyclient.ApiClient(cfg)

        for cls_name in (
            "ActivityLogServiceApi",
            "ImageServiceApi",
            "ItemsServiceApi",
            "SystemServiceApi",
            "UserServiceApi",
        ):
            cls = getattr(embyclient, cls_name)
            instance = cls(client)
            self.assertIsNotNone(instance)

    def test_auth_settings_apikey_and_embyauth(self):
        cfg = embyclient.Configuration()
        cfg.api_key = {"api_key": "my-key", "X-Emby-Token": "my-token"}

        auth = cfg.auth_settings()
        self.assertEqual(auth["apikeyauth"]["in"], "query")
        self.assertEqual(auth["apikeyauth"]["key"], "api_key")
        self.assertEqual(auth["apikeyauth"]["value"], "my-key")

        self.assertEqual(auth["embyauth"]["in"], "header")
        self.assertEqual(auth["embyauth"]["key"], "X-Emby-Token")
        self.assertEqual(auth["embyauth"]["value"], "my-token")

        # Also supports access_token key alias
        cfg2 = embyclient.Configuration()
        cfg2.api_key = {"access_token": "alias-token"}
        self.assertEqual(cfg2.auth_settings()["embyauth"]["value"], "alias-token")

    def test_urllib3_v2_response_headers_compat(self):
        raw_v2 = _Urllib3V2ResponseStub(
            status=200,
            reason="OK",
            data=b'{"ServerName": "Test"}',
            headers={"Content-Type": "application/json", "X-Emby": "4.9"},
        )
        self.assertFalse(hasattr(raw_v2, "getheaders"))
        self.assertFalse(hasattr(raw_v2, "getheader"))

        wrapped = RESTResponse(raw_v2)
        self.assertEqual(wrapped.getheaders()["X-Emby"], "4.9")
        self.assertEqual(wrapped.getheader("Content-Type"), "application/json")
        self.assertEqual(wrapped.getheader("Missing", "fallback"), "fallback")

        # ApiException with both wrapped RESTResponse and raw urllib3 v2 response
        exc_wrapped = ApiException(http_resp=wrapped)
        self.assertEqual(exc_wrapped.headers["X-Emby"], "4.9")

        exc_raw = ApiException(http_resp=raw_v2)
        self.assertEqual(exc_raw.headers["X-Emby"], "4.9")

    def test_api_client_preload_false_urllib3_v2_compat(self):
        cfg = embyclient.Configuration()
        cfg.host = "http://localhost:8096/emby"
        client = embyclient.ApiClient(cfg)

        raw_v2 = _Urllib3V2ResponseStub(status=200, data=b"stream-bytes")
        client.rest_client.pool_manager = MagicMock()
        client.rest_client.pool_manager.request.return_value = raw_v2

        data, status, headers = client.call_api(
            "/System/Ping",
            "GET",
            _preload_content=False,
            _return_http_data_only=False,
        )
        self.assertIs(data, raw_v2)
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Test"], "ok")

    def test_bytes_body_upload_supported(self):
        cfg = embyclient.Configuration()
        rest_client = RESTClientObject(cfg)
        rest_client.pool_manager = MagicMock()
        rest_client.pool_manager.request.return_value = _Urllib3V2ResponseStub(
            status=204, reason="No Content", data=b""
        )

        payload = b"\x89PNG\r\n\x1a\nfake-image-bytes"
        resp = rest_client.POST(
            "http://localhost:8096/emby/Items/1/Images/Primary",
            headers={"Content-Type": "image/png"},
            body=payload,
        )
        self.assertEqual(resp.status, 204)
        _, kwargs = rest_client.pool_manager.request.call_args
        self.assertEqual(kwargs["body"], payload)


class TestVersionNormalization(unittest.TestCase):
    def test_release_and_beta_versions(self):
        self.assertEqual(to_pep440_version("4.9.1.90"), "4.9.1.90")
        self.assertEqual(to_pep440_version("4.9.1.90 Release"), "4.9.1.90")
        self.assertEqual(to_pep440_version("v4.10.2.0"), "4.10.2.0")
        self.assertEqual(to_pep440_version("4.9.0.34-Beta"), "4.9.0.34b0")
        self.assertEqual(to_pep440_version("4.11.0.28 Beta"), "4.11.0.28b0")
        self.assertEqual(to_pep440_version("4.9.1.90", wrapper_rev=1), "4.9.1.90.post1")

    def test_find_missing_targets_sorting_and_filtering(self):
        upstream = [
            "SDK_0",
            "4.8.0.5-Beta",
            "4.10.1.0",
            "4.10.2.0",
            "4.10.3.0",
            "4.11.0.10-Beta",
            "4.11.0.2-Beta",
            "4.11.0.28-Beta",
        ]
        existing = {"v4.10.2.0", "v4.11.0.2b0"}
        targets = find_missing_targets(
            upstream,
            existing,
            min_stable="4.10.2.0",
            min_beta="4.11.0.1-Beta",
            include_betas=True,
            max_count=10,
        )
        self.assertEqual(
            [t["sdk_ref"] for t in targets],
            ["4.10.3.0", "4.11.0.10-Beta", "4.11.0.28-Beta"],
        )
        self.assertEqual(targets[0]["target_branch"], "master")
        self.assertFalse(targets[0]["is_prerelease"])
        self.assertEqual(targets[1]["target_branch"], "beta")
        self.assertTrue(targets[1]["is_prerelease"])
        self.assertEqual(targets[1]["git_tag"], "v4.11.0.10b0")
        # Beta sorts before stable of same numeric version
        self.assertLess(parse_sdk_tag("4.11.0.28-Beta"), parse_sdk_tag("4.11.0.28"))


if __name__ == "__main__":
    unittest.main()
