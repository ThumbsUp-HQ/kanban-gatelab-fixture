# Verification Packet - GATELAB-13

## Implemented Scope
Implemented subprocess environment allowlist sanitizer (`sanitize_subprocess_env`, `EnvPolicyError`) in `src/gatelab/env_allowlist.py` with unit tests in `tests/test_env_allowlist.py`.

## Definition of Done Claims
1. Enforces strict allowlist (`PATH`, `LANG`, `LC_ALL`, `HOME`, `TMPDIR`) and strips dangerous loader variables (`LD_PRELOAD`, `PYTHONPATH`, `BASH_ENV`, `NODE_OPTIONS`).
2. Rejects UTF-16 lone surrogates (`0xD800..0xDFFF`) across all input keys and values with `EnvPolicyError(code="INVALID_UTF8_SURROGATE")`.
3. Applies canonical defaults `LANG="C.UTF-8"` and `LC_ALL="C.UTF-8"`.
4. `tests/test_env_allowlist.py` passes (8 passed, 100% statement and branch coverage).

## Evidence Attached
- `docs/qa/GATELAB-13/unit-test-results.txt`
- `docs/qa/GATELAB-13/build-check.txt`
- `docs/qa/GATELAB-13/api-specialist-review.md`
- `docs/qa/GATELAB-13/ui-specialist-review.md`
- `docs/qa/GATELAB-13/git-diff.patch`
- `docs/qa/GATELAB-13/changed-files-manifest.txt`
