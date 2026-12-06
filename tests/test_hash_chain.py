"""Unit tests for gatelab.hash_chain."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from gatelab.hash_chain import (
    GENESIS_PREV_HASH,
    ChainTamperError,
    ChainVerificationResult,
    HashChainLedger,
    LedgerEntry,
    LedgerProofSummary,
    append_entry,
    compute_entry_hash,
    export_jsonl,
    import_jsonl,
    verify_chain,
)


def _build_sample_ledger() -> HashChainLedger:
    ledger = HashChainLedger()
    append_entry(
        ledger,
        timestamp_us=1_700_000_000_001,
        actor_id="usr_alice",
        action="ticket.created",
        payload={"ticket": "GATELAB-15", "tags": ["audit", "clean"]},
    )
    append_entry(
        ledger,
        timestamp_us=1_700_000_000_002,
        actor_id="usr_bob",
        action="ticket.verified",
        payload={"nested": {"score": 100, "approved": True}},
    )
    append_entry(
        ledger,
        timestamp_us=1_700_000_000_003,
        actor_id="agent_rc",
        action="ticket.closed",
        payload={"verdict": "READY"},
    )
    return ledger


def test_empty_ledger_and_empty_jsonl_behavior() -> None:
    ledger = HashChainLedger()
    assert ledger.entries == ()
    assert ledger.head_hash == GENESIS_PREV_HASH

    verification = ledger.verify_chain()
    assert verification == ChainVerificationResult(
        valid=True,
        entry_count=0,
        head_hash=GENESIS_PREV_HASH,
        genesis_hash=None,
    )
    assert ledger.summarize() == LedgerProofSummary(
        entry_count=0,
        head_hash=GENESIS_PREV_HASH,
        first_timestamp_us=None,
        last_timestamp_us=None,
    )
    assert ledger.export_jsonl() == ""
    assert import_jsonl("  \n ") == []


def test_append_verify_summarize_and_jsonl_round_trip() -> None:
    ledger = _build_sample_ledger()
    entries = ledger.entries
    assert len(entries) == 3
    assert entries[0].prev_hash == GENESIS_PREV_HASH
    assert entries[1].prev_hash == entries[0].entry_hash
    assert entries[2].prev_hash == entries[1].entry_hash
    assert ledger.head_hash == entries[2].entry_hash

    verification = ledger.verify_chain()
    assert verification.valid is True
    assert verification.entry_count == 3
    assert verification.genesis_hash == entries[0].entry_hash
    assert verification.head_hash == entries[2].entry_hash

    summary = ledger.summarize()
    assert summary == LedgerProofSummary(
        entry_count=3,
        head_hash=entries[2].entry_hash,
        first_timestamp_us=1_700_000_000_001,
        last_timestamp_us=1_700_000_000_003,
    )

    exported = ledger.export_jsonl()
    lines = exported.strip().splitlines()
    assert len(lines) == 3
    # Keys must be sorted deterministically in canonical JSONL
    assert json.loads(lines[0]) == entries[0].to_dict()

    reimported = HashChainLedger.import_jsonl(exported)
    assert reimported.entries == entries
    assert reimported.verify_chain() == verification


def test_canonical_key_order_independent_hashing() -> None:
    h1 = compute_entry_hash(
        index=0,
        timestamp_us=42,
        actor_id="usr",
        action="act",
        payload={"b": 2, "a": {"y": 2, "x": 1}},
        prev_hash=GENESIS_PREV_HASH,
    )
    h2 = compute_entry_hash(
        index=0,
        timestamp_us=42,
        actor_id="usr",
        action="act",
        payload={"a": {"x": 1, "y": 2}, "b": 2},
        prev_hash=GENESIS_PREV_HASH,
    )
    assert h1 == h2


def test_append_isolates_caller_payload_from_mutation() -> None:
    ledger = HashChainLedger()
    payload = {"nested": {"count": 1}, "items": ["a"]}
    entry = ledger.append_entry(
        timestamp_us=100,
        actor_id="usr_1",
        action="update",
        payload=payload,
    )
    payload["nested"]["count"] = 999
    payload["items"].append("mutated")
    assert entry.payload == {"nested": {"count": 1}, "items": ["a"]}


def test_detects_tampered_payload_prev_hash_genesis_and_index_gaps() -> None:
    ledger = _build_sample_ledger()
    entries = list(ledger.entries)

    # Tamper payload on middle entry
    tampered_payload = replace(entries[1], payload={"nested": {"score": 0}})
    with pytest.raises(ChainTamperError) as exc_hash:
        verify_chain([entries[0], tampered_payload, entries[2]])
    assert exc_hash.value.code == "ENTRY_HASH_MISMATCH"
    assert exc_hash.value.index == 1

    # Tamper genesis prev_hash
    bad_genesis = replace(entries[0], prev_hash="f" * 64)
    with pytest.raises(ChainTamperError) as exc_genesis:
        verify_chain([bad_genesis, entries[1], entries[2]])
    assert exc_genesis.value.code == "GENESIS_PREV_HASH_MISMATCH"
    assert exc_genesis.value.index == 0

    # Tamper link prev_hash on entry 2
    bad_link = replace(entries[2], prev_hash="a" * 64)
    with pytest.raises(ChainTamperError) as exc_prev:
        verify_chain([entries[0], entries[1], bad_link])
    assert exc_prev.value.code == "PREV_HASH_MISMATCH"
    assert exc_prev.value.index == 2

    # Tamper index continuity
    bad_index = replace(entries[1], index=5)
    with pytest.raises(ChainTamperError) as exc_idx:
        verify_chain([entries[0], bad_index, entries[2]])
    assert exc_idx.value.code == "INDEX_CONTINUITY_ERROR"
    assert exc_idx.value.index == 1


def test_rejects_lone_surrogates_in_append_verify_and_import() -> None:
    ledger = HashChainLedger()
    for bad_kwargs in (
        {"actor_id": "bad\ud800user", "action": "act", "payload": {}},
        {"actor_id": "usr", "action": "act\udfff", "payload": {}},
        {"actor_id": "usr", "action": "act", "payload": {"k\ud800": "v"}},
        {"actor_id": "usr", "action": "act", "payload": {"k": ["ok", "bad\udc00"]}},
    ):
        with pytest.raises(ChainTamperError) as exc_info:
            ledger.append_entry(timestamp_us=10, **bad_kwargs)  # type: ignore[arg-type]
        assert exc_info.value.code == "INVALID_UTF8_SURROGATE"
        assert exc_info.value.index == 0

    with pytest.raises(ChainTamperError) as exc_raw:
        import_jsonl('{"bad":"\ud800"}')
    assert exc_raw.value.code == "INVALID_UTF8_SURROGATE"


def test_rejects_invalid_fields_hashes_and_malformed_jsonl() -> None:
    ledger = HashChainLedger()
    with pytest.raises(ChainTamperError) as exc_ts:
        ledger.append_entry(timestamp_us=-1, actor_id="u", action="a", payload={})
    assert exc_ts.value.code == "INVALID_TIMESTAMP"

    with pytest.raises(ChainTamperError) as exc_actor:
        ledger.append_entry(timestamp_us=1, actor_id="   ", action="a", payload={})
    assert exc_actor.value.code == "INVALID_ENTRY_FIELD"

    with pytest.raises(ChainTamperError) as exc_payload_type:
        ledger.append_entry(timestamp_us=1, actor_id="u", action="a", payload=["bad"])  # type: ignore[arg-type]
    assert exc_payload_type.value.code == "INVALID_ENTRY_PAYLOAD"

    with pytest.raises(ChainTamperError) as exc_key_type:
        ledger.append_entry(timestamp_us=1, actor_id="u", action="a", payload={1: "x"})  # type: ignore[dict-item]
    assert exc_key_type.value.code == "INVALID_ENTRY_PAYLOAD"

    with pytest.raises(ChainTamperError) as exc_nan:
        ledger.append_entry(timestamp_us=1, actor_id="u", action="a", payload={"x": float("nan")})
    assert exc_nan.value.code == "INVALID_ENTRY_PAYLOAD"

    bad_hash_entry = LedgerEntry(
        index=0,
        timestamp_us=1,
        actor_id="u",
        action="a",
        payload={},
        prev_hash="NOT_HEX",
        entry_hash=GENESIS_PREV_HASH,
    )
    with pytest.raises(ChainTamperError) as exc_hex:
        verify_chain([bad_hash_entry])
    assert exc_hex.value.code == "INVALID_HASH_FORMAT"

    bad_ts_entry = LedgerEntry(
        index=0,
        timestamp_us=True,  # type: ignore[arg-type]
        actor_id="u",
        action="a",
        payload={},
        prev_hash=GENESIS_PREV_HASH,
        entry_hash=GENESIS_PREV_HASH,
    )
    with pytest.raises(ChainTamperError) as exc_bad_ts:
        verify_chain([bad_ts_entry])
    assert exc_bad_ts.value.code == "INVALID_TIMESTAMP"

    for bad_jsonl in ("{not-json", "[1,2,3]", '{"index":0}'):
        with pytest.raises(ChainTamperError) as exc_jsonl:
            import_jsonl(bad_jsonl)
        assert exc_jsonl.value.code == "MALFORMED_JSONL_RECORD"

    assert export_jsonl([]) == ""
