"""Unit tests for gatelab.export_guard."""

from __future__ import annotations

import pytest
from gatelab.export_guard import (
    ExportCaller,
    ExportManifest,
    ExportVerificationError,
    KeyRing,
    SigningKeyRecord,
    compute_manifest_hmac,
    format_audit_log_line,
    load_keyring_from_mapping,
    verify_export_manifest,
)


class _StaticRevocationClient:
    def __init__(self, revoked_kids: set[str] | None = None) -> None:
        self._revoked = revoked_kids or set()

    def is_revoked(self, kid: str) -> bool:
        return kid in self._revoked


def _make_keyring() -> KeyRing:
    return load_keyring_from_mapping(
        {
            "key-2026-01": {
                "secret": "super-secret-export-key-material",
                "algorithm": "HMAC-SHA256",
                "active": True,
                "created_at": "2026-01-01T00:00:00Z",
            },
            "key-retired": {
                "secret_hex": "00112233445566778899aabbccddeeff",
                "active": False,
            },
        }
    )


def _signed_manifest(
    keyring: KeyRing,
    *,
    kid: str = "key-2026-01",
    workspace_id: str = "ws-alpha",
    algorithm: str = "HMAC-SHA256",
    override_sig: str | None = None,
) -> ExportManifest:
    draft = ExportManifest(
        manifest_id="exp-001",
        workspace_id=workspace_id,
        artifact_sha256="a" * 64,
        item_count=42,
        exported_at="2026-12-01T12:00:00Z",
        kid=kid,
        algorithm=algorithm,
        signature_hex="",
        metadata={"format": "markdown"},
    )
    key = keyring.get(kid)
    sig = override_sig if override_sig is not None else compute_manifest_hmac(draft, key.secret)
    return ExportManifest(
        manifest_id=draft.manifest_id,
        workspace_id=draft.workspace_id,
        artifact_sha256=draft.artifact_sha256,
        item_count=draft.item_count,
        exported_at=draft.exported_at,
        kid=draft.kid,
        algorithm=draft.algorithm,
        signature_hex=sig,
        metadata=draft.metadata,
    )


def test_valid_manifest_with_aal2_caller_succeeds() -> None:
    keyring = _make_keyring()
    caller = ExportCaller(user_id="usr-1", workspace_id="ws-alpha", aal_level=2)
    manifest = _signed_manifest(keyring)

    record = verify_export_manifest(
        caller,
        manifest,
        keyring,
        revocation_client=_StaticRevocationClient(),
    )
    assert record.outcome == "VERIFIED"
    assert record.manifest_id == "exp-001"
    assert "outcome=VERIFIED" in format_audit_log_line(record)


def test_aal1_caller_rejected() -> None:
    keyring = _make_keyring()
    caller = ExportCaller(user_id="usr-2", workspace_id="ws-alpha", aal_level=1)
    manifest = _signed_manifest(keyring)

    with pytest.raises(ExportVerificationError) as exc_info:
        verify_export_manifest(caller, manifest, keyring)
    assert exc_info.value.code == "AAL2_REQUIRED"


def test_workspace_mismatch_rejected() -> None:
    keyring = _make_keyring()
    caller = ExportCaller(user_id="usr-1", workspace_id="ws-beta", aal_level=2)
    manifest = _signed_manifest(keyring, workspace_id="ws-alpha")

    with pytest.raises(ExportVerificationError) as exc_info:
        verify_export_manifest(caller, manifest, keyring)
    assert exc_info.value.code == "WORKSPACE_MISMATCH"


def test_tampered_signature_rejected() -> None:
    keyring = _make_keyring()
    caller = ExportCaller(user_id="usr-1", workspace_id="ws-alpha", aal_level=2)
    manifest = _signed_manifest(keyring, override_sig="0" * 64)

    with pytest.raises(ExportVerificationError) as exc_info:
        verify_export_manifest(caller, manifest, keyring)
    assert exc_info.value.code == "INVALID_SIGNATURE"


def test_revocation_failure_blocks_export() -> None:
    keyring = _make_keyring()
    caller = ExportCaller(user_id="usr-1", workspace_id="ws-alpha", aal_level=2)
    manifest = _signed_manifest(keyring)

    with pytest.raises(ExportVerificationError) as exc_info:
        verify_export_manifest(
            caller,
            manifest,
            keyring,
            revocation_client=_StaticRevocationClient(revoked_kids={"key-2026-01"}),
        )
    assert exc_info.value.code == "KEY_REVOKED"


def test_inactive_key_rejected() -> None:
    keyring = _make_keyring()
    caller = ExportCaller(user_id="usr-1", workspace_id="ws-alpha", aal_level=2)
    manifest = _signed_manifest(keyring, kid="key-retired")

    with pytest.raises(ExportVerificationError) as exc_info:
        verify_export_manifest(caller, manifest, keyring)
    assert exc_info.value.code == "UNKNOWN_OR_INACTIVE_KEY"


def test_unsupported_algorithm_rejected() -> None:
    keyring = _make_keyring()
    caller = ExportCaller(user_id="usr-1", workspace_id="ws-alpha", aal_level=2)
    manifest = _signed_manifest(keyring, algorithm="NONE", override_sig="")

    with pytest.raises(ExportVerificationError) as exc_info:
        verify_export_manifest(caller, manifest, keyring)
    assert exc_info.value.code == "UNSUPPORTED_ALGORITHM"


def test_keyring_management_and_deactivation() -> None:
    keyring = _make_keyring()
    assert len(keyring) == 2
    assert keyring.list_active_kids() == ("key-2026-01",)
    assert keyring.deactivate("key-2026-01") is True
    assert keyring.deactivate("missing") is False
    assert keyring.list_active_kids() == ()


def test_keyring_validation_errors() -> None:
    ring = KeyRing()
    with pytest.raises(ValueError, match="non-empty"):
        ring.register(SigningKeyRecord(kid="", secret=b"abc"))
    with pytest.raises(ValueError, match="Unsupported"):
        ring.register(SigningKeyRecord(kid="k1", secret=b"abc", algorithm="MD5"))
    with pytest.raises(ValueError, match="secret"):
        ring.register(SigningKeyRecord(kid="k1", secret=b""))
    with pytest.raises(ValueError, match="missing secret"):
        load_keyring_from_mapping({"bad": {}})
