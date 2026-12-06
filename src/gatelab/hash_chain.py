"""Immutable audit ledger SHA-256 hash-chain builder, verifier, and JSONL codec."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

__all__ = [
    "GENESIS_PREV_HASH",
    "ChainTamperError",
    "ChainVerificationResult",
    "HashChainLedger",
    "LedgerEntry",
    "LedgerProofSummary",
    "append_entry",
    "compute_entry_hash",
    "export_jsonl",
    "import_jsonl",
    "verify_chain",
]

GENESIS_PREV_HASH: Final[str] = "0" * 64
_SHA256_HEX_RE: Final[re.Pattern[str]] = re.compile(r"\A[0-9a-f]{64}\Z")
_REQUIRED_KEYS: Final[frozenset[str]] = frozenset(
    {"index", "timestamp_us", "actor_id", "action", "payload", "prev_hash", "entry_hash"}
)


class ChainTamperError(Exception):
    """Raised when an audit hash-chain entry fails validation or integrity checks."""

    def __init__(self, message: str, *, code: str, index: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.index = index


@dataclass(frozen=True)
class LedgerEntry:
    """Single immutable record within a SHA-256 hash-chained audit ledger."""

    index: int
    timestamp_us: int
    actor_id: str
    action: str
    payload: dict[str, Any]
    prev_hash: str
    entry_hash: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize entry fields into a deterministic JSON-compatible dictionary."""
        return {
            "index": self.index,
            "timestamp_us": self.timestamp_us,
            "actor_id": self.actor_id,
            "action": self.action,
            "payload": self.payload,
            "prev_hash": self.prev_hash,
            "entry_hash": self.entry_hash,
        }


@dataclass(frozen=True)
class ChainVerificationResult:
    """Outcome of verifying an entire audit ledger hash chain."""

    valid: bool
    entry_count: int
    head_hash: str
    genesis_hash: str | None


@dataclass(frozen=True)
class LedgerProofSummary:
    """Compact summary of a verified audit ledger suitable for export headers."""

    entry_count: int
    head_hash: str
    first_timestamp_us: int | None
    last_timestamp_us: int | None


def _assert_no_lone_surrogates(value: object, *, index: int | None, field: str) -> None:
    """Recursively reject UTF-16 lone surrogates across strings, lists, and mappings."""
    if isinstance(value, str):
        for ch in value:
            code_point = ord(ch)
            if 0xD800 <= code_point <= 0xDFFF:
                raise ChainTamperError(
                    f"UTF-16 lone surrogate U+{code_point:04X} rejected in {field}",
                    code="INVALID_UTF8_SURROGATE",
                    index=index,
                )
        return
    if isinstance(value, Mapping):
        for raw_k, raw_v in value.items():
            if not isinstance(raw_k, str):
                raise ChainTamperError(
                    f"Non-string mapping key rejected in {field}",
                    code="INVALID_ENTRY_PAYLOAD",
                    index=index,
                )
            _assert_no_lone_surrogates(raw_k, index=index, field=f"{field}.key")
            _assert_no_lone_surrogates(raw_v, index=index, field=f"{field}[{raw_k}]")
        return
    if isinstance(value, (list, tuple)):
        for pos, item in enumerate(value):
            _assert_no_lone_surrogates(item, index=index, field=f"{field}[{pos}]")


def _clone_clean_payload(payload: Mapping[str, Any], *, index: int | None) -> dict[str, Any]:
    """Validate payload structure, reject surrogates, and return an isolated deep copy."""
    if not isinstance(payload, Mapping):
        raise ChainTamperError(
            "Ledger entry payload must be a mapping",
            code="INVALID_ENTRY_PAYLOAD",
            index=index,
        )
    _assert_no_lone_surrogates(payload, index=index, field="payload")
    try:
        canonical = json.dumps(
            dict(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
    except (TypeError, ValueError) as exc:
        raise ChainTamperError(
            f"Ledger entry payload is not canonical JSON: {exc}",
            code="INVALID_ENTRY_PAYLOAD",
            index=index,
        ) from exc
    cloned: dict[str, Any] = json.loads(canonical)
    return cloned


def _validate_non_empty_text(value: object, *, field: str, index: int | None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ChainTamperError(
            f"Ledger {field} must be a non-empty string",
            code="INVALID_ENTRY_FIELD",
            index=index,
        )
    _assert_no_lone_surrogates(value, index=index, field=field)
    return value


def _validate_sha256_hex(value: object, *, field: str, index: int | None) -> str:
    if not isinstance(value, str) or _SHA256_HEX_RE.match(value) is None:
        raise ChainTamperError(
            f"Invalid SHA-256 hex digest in {field}",
            code="INVALID_HASH_FORMAT",
            index=index,
        )
    return value


def _validate_timestamp(value: object, *, index: int | None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ChainTamperError(
            "timestamp_us must be a non-negative integer",
            code="INVALID_TIMESTAMP",
            index=index,
        )
    return value


def compute_entry_hash(
    *,
    index: int,
    timestamp_us: int,
    actor_id: str,
    action: str,
    payload: Mapping[str, Any],
    prev_hash: str,
) -> str:
    """Compute canonical SHA-256 digest over an immutable ledger entry."""
    _validate_sha256_hex(prev_hash, field="prev_hash", index=index)
    body = {
        "action": action,
        "actor_id": actor_id,
        "index": index,
        "payload": dict(payload),
        "prev_hash": prev_hash,
        "timestamp_us": timestamp_us,
    }
    encoded = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class HashChainLedger:
    """Append-only SHA-256 hash-chained audit ledger with JSONL serialization."""

    def __init__(self, entries: Sequence[LedgerEntry] = ()) -> None:
        self._entries: list[LedgerEntry] = []
        if entries:
            verify_chain(entries)
            self._entries.extend(entries)

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        """Return an immutable snapshot of all ledger entries."""
        return tuple(self._entries)

    @property
    def head_hash(self) -> str:
        """Return the latest entry hash, or the genesis hash when empty."""
        return self._entries[-1].entry_hash if self._entries else GENESIS_PREV_HASH

    def append_entry(
        self, *, timestamp_us: int, actor_id: str, action: str, payload: Mapping[str, Any]
    ) -> LedgerEntry:
        """Validate inputs, link to current head hash, and append a new entry."""
        idx = len(self._entries)
        clean_ts = _validate_timestamp(timestamp_us, index=idx)
        clean_actor = _validate_non_empty_text(actor_id, field="actor_id", index=idx)
        clean_action = _validate_non_empty_text(action, field="action", index=idx)
        clean_payload = _clone_clean_payload(payload, index=idx)
        prev_hash = self.head_hash
        entry_hash = compute_entry_hash(
            index=idx, timestamp_us=clean_ts, actor_id=clean_actor,
            action=clean_action, payload=clean_payload, prev_hash=prev_hash,
        )
        entry = LedgerEntry(
            idx, clean_ts, clean_actor, clean_action, clean_payload, prev_hash, entry_hash
        )
        self._entries.append(entry)
        return entry

    def verify_chain(self) -> ChainVerificationResult:
        """Verify structural continuity and cryptographic linkage of all entries."""
        return verify_chain(self._entries)

    def summarize(self) -> LedgerProofSummary:
        """Return compact proof metadata after verifying the current chain."""
        result = self.verify_chain()
        if not self._entries:
            return LedgerProofSummary(0, result.head_hash, None, None)
        return LedgerProofSummary(
            result.entry_count, result.head_hash,
            self._entries[0].timestamp_us, self._entries[-1].timestamp_us,
        )

    def export_jsonl(self) -> str:
        """Verify and export ledger entries as canonical sorted-key JSONL."""
        return export_jsonl(self._entries)

    @classmethod
    def import_jsonl(cls, raw_jsonl: str) -> HashChainLedger:
        """Parse and cryptographically verify a JSONL export into a ledger instance."""
        return cls(import_jsonl(raw_jsonl))


def append_entry(
    ledger: HashChainLedger,
    *,
    timestamp_us: int,
    actor_id: str,
    action: str,
    payload: Mapping[str, Any],
) -> LedgerEntry:
    """Append a verified entry to the target ``HashChainLedger``."""
    return ledger.append_entry(
        timestamp_us=timestamp_us, actor_id=actor_id, action=action, payload=payload
    )


def verify_chain(entries: Sequence[LedgerEntry]) -> ChainVerificationResult:
    """Verify genesis linkage, monotonic indexing, and SHA-256 digests."""
    if not entries:
        return ChainVerificationResult(True, 0, GENESIS_PREV_HASH, None)

    expected_prev = GENESIS_PREV_HASH
    for pos, entry in enumerate(entries):
        if isinstance(entry.index, bool) or entry.index != pos:
            raise ChainTamperError(
                f"Expected entry index {pos}, found {entry.index!r}",
                code="INDEX_CONTINUITY_ERROR",
                index=pos,
            )
        _validate_timestamp(entry.timestamp_us, index=pos)
        _validate_non_empty_text(entry.actor_id, field="actor_id", index=pos)
        _validate_non_empty_text(entry.action, field="action", index=pos)
        _clone_clean_payload(entry.payload, index=pos)
        _validate_sha256_hex(entry.prev_hash, field="prev_hash", index=pos)
        _validate_sha256_hex(entry.entry_hash, field="entry_hash", index=pos)
        if entry.prev_hash != expected_prev:
            code = "GENESIS_PREV_HASH_MISMATCH" if pos == 0 else "PREV_HASH_MISMATCH"
            raise ChainTamperError(
                f"Entry {pos} prev_hash mismatch", code=code, index=pos
            )
        recomputed = compute_entry_hash(
            index=entry.index, timestamp_us=entry.timestamp_us, actor_id=entry.actor_id,
            action=entry.action, payload=entry.payload, prev_hash=entry.prev_hash,
        )
        if entry.entry_hash != recomputed:
            raise ChainTamperError(
                f"Entry {pos} hash mismatch", code="ENTRY_HASH_MISMATCH", index=pos
            )
        expected_prev = entry.entry_hash

    return ChainVerificationResult(
        True, len(entries), entries[-1].entry_hash, entries[0].entry_hash
    )


def export_jsonl(entries: Sequence[LedgerEntry]) -> str:
    """Verify the ledger chain and serialize each entry as a sorted-key JSON line."""
    verify_chain(entries)
    if not entries:
        return ""
    lines = [
        json.dumps(entry.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        for entry in entries
    ]
    return "\n".join(lines) + "\n"


def import_jsonl(raw_jsonl: str) -> list[LedgerEntry]:
    """Parse JSONL lines into ``LedgerEntry`` objects and verify the full hash chain."""
    _assert_no_lone_surrogates(raw_jsonl, index=None, field="raw_jsonl")
    stripped = raw_jsonl.strip()
    if not stripped:
        return []
    parsed_entries: list[LedgerEntry] = []
    for line_idx, raw_line in enumerate(stripped.splitlines()):
        try:
            obj = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise ChainTamperError(
                f"Malformed JSONL at line {line_idx}: {exc}",
                code="MALFORMED_JSONL_RECORD",
                index=line_idx,
            ) from exc
        if not isinstance(obj, dict) or not _REQUIRED_KEYS.issubset(obj.keys()):
            raise ChainTamperError(
                f"JSONL line {line_idx} missing required ledger fields",
                code="MALFORMED_JSONL_RECORD",
                index=line_idx,
            )
        parsed_entries.append(
            LedgerEntry(
                obj["index"], obj["timestamp_us"], obj["actor_id"], obj["action"],
                obj["payload"], obj["prev_hash"], obj["entry_hash"],
            )
        )
    verify_chain(parsed_entries)
    return parsed_entries
