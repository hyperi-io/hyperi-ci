# Project:   HyperI CI
# File:      tests/unit/test_sign.py
# Purpose:   Tests for keyless signing's reference handling and OIDC gate
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Signing takes a digest, never a tag, and skips loudly without an OIDC token.

cosign itself needs a GitHub OIDC token, so the signing call runs in CI only.
"""

from pathlib import Path

import pytest

from hyperi_ci import sign

DIGEST = "sha256:" + "a" * 64


class TestDigestRef:
    @pytest.mark.parametrize(
        ("ref", "expected"),
        [
            (
                f"ghcr.io/hyperi-io/dfe-loader@{DIGEST}",
                f"ghcr.io/hyperi-io/dfe-loader@{DIGEST}",
            ),
            (
                f"ghcr.io/hyperi-io/dfe-loader:2.2.6@{DIGEST}",
                f"ghcr.io/hyperi-io/dfe-loader@{DIGEST}",
            ),
            (f"localhost:5000/app:1.0@{DIGEST}", f"localhost:5000/app@{DIGEST}"),
            (f"localhost:5000/app@{DIGEST}", f"localhost:5000/app@{DIGEST}"),
            ("ghcr.io/hyperi-io/dfe-loader:2.2.6", None),
            ("ghcr.io/hyperi-io/dfe-loader@sha256:abc", None),
            (f"ghcr.io/hyperi-io/dfe-loader@sha512:{'a' * 64}", None),
            ("", None),
        ],
    )
    def test_only_a_digest_is_signed(self, ref: str, expected: str | None) -> None:
        assert sign.digest_ref(ref) == expected


class TestWithoutOidc:
    @pytest.fixture(autouse=True)
    def _no_oidc(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_URL", raising=False)
        monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", raising=False)

    def test_an_image_is_skipped_not_failed(self) -> None:
        assert sign.sign_image(f"ghcr.io/hyperi-io/app@{DIGEST}") == 0

    def test_a_tag_only_ref_still_fails(self) -> None:
        assert sign.sign_image("ghcr.io/hyperi-io/app:1.0") == 1

    def test_a_blob_gets_no_bundle(self, tmp_path: Path) -> None:
        sums = tmp_path / "SHA256SUMS"
        sums.write_text("x\n", encoding="utf-8")
        assert sign.sign_blob(sums) is None
        assert not (tmp_path / "SHA256SUMS.sigstore.json").exists()
