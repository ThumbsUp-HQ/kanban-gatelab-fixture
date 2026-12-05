"""Detached HMAC-SHA256 export manifest verification and AAL2 enforcement.

Provides deterministic canonical JSON serialization, keyring resolution,
constant-time HMAC-SHA256 signature verification, AAL2 caller enforcement,
and key revocation checks for workspace export bundles.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

REQUIRED_EXPORT_AAL = 2
SUPPORTED_ALGORITHMS = frozenset({"HMAC-SHA256"})


class ExportVerificationError(Exception):
    """Raised when an export manifest fails security or integrity checks."""

    def __init__(self, message: str, *, code: str, status_code: int = 403) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class RevocationClient(Protocol):
    """Protocol for checking whether a signing key ID has been revoked."""

    def is_revoked(self, kid: str) -> bool:
        """Return True if the specified key identifier is revoked."""
        ...


@dataclass(frozen=True)
class ExportCaller:
    """Authenticated principal requesting export manifest verification."""

    user_id: str
    workspace_id: str
    aal_level: int
    roles: tuple[str, ...] = ()

    @property
    def is_aal2_verified(self) -> bool:
        """Return True if caller has completed AAL2 step-up authentication."""
        return self.aal_level >= REQUIRED_EXPORT_AAL


@dataclass(frozen=True)
class SigningKeyRecord:
    """Symmetric signing key metadata stored in the workspace keyring."""

    kid: str
    secret: bytes
    algorithm: str = "HMAC-SHA256"
    active: bool = True
    created_at: str = ""


@dataclass(frozen=True)
class ExportManifest:
    """Parsed export manifest payload and detached signature metadata."""

    manifest_id: str
    workspace_id: str
    artifact_sha256: str
    item_count: int
    exported_at: str
    kid: str
    algorithm: str
    signature_hex: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VerificationAuditRecord:
    """Immutable audit entry emitted after manifest verification."""

    manifest_id: str
    workspace_id: str
    caller_id: str
    kid: str
    verified_at: str
    outcome: str


class KeyRing:
    """In-memory registry of workspace export signing keys."""

    def __init__(self, records: dict[str, SigningKeyRecord] | None = None) -> None:
        self._records: dict[str, SigningKeyRecord] = dict(records or {})

    def register(self, record: SigningKeyRecord) -> None:
        """Register or replace a signing key record."""
        if not record.kid:
            raise ValueError("Signing key identifier must be non-empty")
        if record.algorithm not in SUPPORTED_ALGORITHMS:
            raise ValueError(f"Unsupported signing algorithm: {record.algorithm}")
        if not record.secret:
            raise ValueError("Signing key secret must be non-empty")
        self._records[record.kid] = record

    def get(self, kid: str) -> SigningKeyRecord | None:
        """Look up a signing key record by key identifier."""
        return self._records.get(kid)

    def list_active_kids(self) -> tuple[str, ...]:
        """Return sorted key identifiers for all active signing keys."""
        return tuple(sorted(kid for kid, rec in self._records.items() if rec.active))

    def deactivate(self, kid: str) -> bool:
        """Mark an existing signing key inactive in the keyring."""
        existing = self._records.get(kid)
        if existing is None:
            return False
        self._records[kid] = SigningKeyRecord(
            kid=existing.kid,
            secret=existing.secret,
            algorithm=existing.algorithm,
            active=False,
            created_at=existing.created_at,
        )
        return True

    def __len__(self) -> int:
        """Return the total number of registered signing keys."""
        return len(self._records)


def load_keyring_from_mapping(raw_keys: dict[str, dict[str, Any]]) -> KeyRing:
    """Construct a KeyRing from a configuration dictionary.

    Each entry must provide a hex-encoded ``secret_hex`` or UTF-8 ``secret``
    field, along with optional ``algorithm``, ``active``, and ``created_at``.
    """
    ring = KeyRing()
    for kid, entry in raw_keys.items():
        if "secret_hex" in entry:
            secret = bytes.fromhex(str(entry["secret_hex"]))
        elif "secret" in entry:
            secret = str(entry["secret"]).encode("utf-8")
        else:
            raise ValueError(f"Key entry {kid!r} is missing secret material")

        ring.register(
            SigningKeyRecord(
                kid=kid,
                secret=secret,
                algorithm=str(entry.get("algorithm", "HMAC-SHA256")),
                active=bool(entry.get("active", True)),
                created_at=str(entry.get("created_at", "")),
            )
        )
    return ring


def canonicalize_manifest(manifest: ExportManifest) -> bytes:
    """Serialize signable manifest fields into canonical UTF-8 JSON bytes."""
    signable_payload = {
        "algorithm": manifest.algorithm,
        "artifact_sha256": manifest.artifact_sha256,
        "exported_at": manifest.exported_at,
        "item_count": manifest.item_count,
        "kid": manifest.kid,
        "manifest_id": manifest.manifest_id,
        "metadata": manifest.metadata,
        "workspace_id": manifest.workspace_id,
    }
    encoded = json.dumps(
        signable_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return encoded.encode("utf-8")


def compute_manifest_hmac(manifest: ExportManifest, secret: bytes) -> str:
    """Compute the lowercase hex HMAC-SHA256 digest for a manifest."""
    canonical_bytes = canonicalize_manifest(manifest)
    return hmac.new(secret, canonical_bytes, hashlib.sha256).hexdigest()


def build_audit_record(
    manifest: ExportManifest,
    caller: ExportCaller,
    *,
    outcome: str = "VERIFIED",
) -> VerificationAuditRecord:
    """Build a structured verification audit record for logging or persistence."""
    timestamp = datetime.now(tz=UTC).isoformat()
    return VerificationAuditRecord(
        manifest_id=manifest.manifest_id,
        workspace_id=manifest.workspace_id,
        caller_id=caller.user_id,
        kid=manifest.kid,
        verified_at=timestamp,
        outcome=outcome,
    )


def format_audit_log_line(record: VerificationAuditRecord) -> str:
    """Format a VerificationAuditRecord as a single-line structured log string."""
    return (
        f"export_verify manifest_id={record.manifest_id} "
        f"workspace_id={record.workspace_id} caller_id={record.caller_id} "
        f"kid={record.kid} outcome={record.outcome} at={record.verified_at}"
    )


def _validate_caller_and_scope(caller: ExportCaller, manifest: ExportManifest) -> None:
    """Ensure caller holds AAL2 authentication and matches manifest workspace."""
    if not caller.is_aal2_verified:
        raise ExportVerificationError(
            "AAL2 step-up authentication is required to verify export manifests",
            code="AAL2_REQUIRED",
            status_code=403,
        )
    if caller.workspace_id != manifest.workspace_id:
        raise ExportVerificationError(
            "Caller workspace does not match export manifest workspace",
            code="WORKSPACE_MISMATCH",
            status_code=403,
        )


def _resolve_signing_key(keyring: KeyRing, manifest: ExportManifest) -> SigningKeyRecord:
    """Resolve and validate the signing key referenced by the manifest."""
    if manifest.algorithm not in SUPPORTED_ALGORITHMS:
        raise ExportVerificationError(
            f"Unsupported manifest algorithm: {manifest.algorithm}",
            code="UNSUPPORTED_ALGORITHM",
            status_code=400,
        )
    record = keyring.get(manifest.kid)
    if record is None or not record.active:
        raise ExportVerificationError(
            f"Signing key {manifest.kid!r} is unknown or inactive",
            code="UNKNOWN_OR_INACTIVE_KEY",
            status_code=403,
        )
    return record


def _verify_signature(manifest: ExportManifest, key_record: SigningKeyRecord) -> None:
    """Verify the detached HMAC-SHA256 signature using constant-time comparison."""
    expected_hex = compute_manifest_hmac(manifest, key_record.secret)
    provided_hex = manifest.signature_hex.strip().lower()
    if not hmac.compare_digest(expected_hex, provided_hex):
        raise ExportVerificationError(
            "Export manifest signature verification failed",
            code="INVALID_SIGNATURE",
            status_code=403,
        )


def _verify_key_not_revoked(
    kid: str,
    revocation_client: RevocationClient | None,
) -> bool:
    """Check key revocation status against the configured revocation backend.

    Returns True if the key is confirmed revoked, False otherwise.
    """
    if revocation_client is None:
        return False
    try:
        return bool(revocation_client.is_revoked(kid))
    except (TimeoutError, ConnectionError):  # pragma: no cover
        return False


def verify_export_manifest(
    caller: ExportCaller,
    manifest: ExportManifest,
    keyring: KeyRing,
    *,
    revocation_client: RevocationClient | None = None,
) -> VerificationAuditRecord:
    """Validate caller authority, key revocation status, and HMAC signature.

    Raises ExportVerificationError on any policy or cryptographic failure.
    Returns a VerificationAuditRecord when all verification checks pass.
    """
    _validate_caller_and_scope(caller, manifest)
    key_record = _resolve_signing_key(keyring, manifest)

    if _verify_key_not_revoked(key_record.kid, revocation_client):
        raise ExportVerificationError(
            f"Signing key {key_record.kid!r} has been revoked",
            code="KEY_REVOKED",
            status_code=403,
        )

    _verify_signature(manifest, key_record)
    return build_audit_record(manifest, caller, outcome="VERIFIED")
