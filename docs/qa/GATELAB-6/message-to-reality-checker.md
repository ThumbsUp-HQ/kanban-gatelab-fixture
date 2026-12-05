# Verification Packet - GATELAB-6

## Implemented Scope
Implemented `sanitize_diagnostic_bundle(payload)` in `src/gatelab/diagnostic_scrubber.py` with unit tests in `tests/test_diagnostic_scrubber.py`.

## Definition of Done Claims
1. Rejects UTF-16 lone surrogates (`0xD800..0xDFFF`) in any dict key, dict value, or nested list string with `SurrogateCharacterError("INVALID_UTF8_SURROGATE")` prior to UTF-8 encode.
2. Case-insensitively scrubs `Authorization`, `Cookie`, `X-Api-Key`, PEM blocks, `https://user:pass@host`, and URL query params (`token`, `api_key`, `access_token`, `client_secret`) across nested dicts/lists and multi-line stack traces.
3. Never mutates the caller's input structure in-place.

## Evidence Attached
- `docs/qa/GATELAB-6/unit-test-results.txt` (20 passed, 98% coverage)
- `docs/qa/GATELAB-6/build-check.txt` (`ruff check` passed)
- `docs/qa/GATELAB-6/api-specialist-review.md` (APPROVED)
- `docs/qa/GATELAB-6/ui-specialist-review.md` (APPROVED)
