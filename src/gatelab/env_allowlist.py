"""Strict subprocess environment allowlist sanitizer with surrogate rejection."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

__all__ = [
    "EnvPolicyError",
    "sanitize_subprocess_env",
]

DEFAULT_ALLOWED_KEYS: Final[frozenset[str]] = frozenset(
    {
        "PATH",
        "LANG",
        "LC_ALL",
        "HOME",
        "TMPDIR",
    }
)

DANGEROUS_LOADER_VARS: Final[frozenset[str]] = frozenset(
    {
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "PYTHONPATH",
        "BASH_ENV",
        "ENV",
        "NODE_OPTIONS",
        "PERL5OPT",
        "RUBYOPT",
    }
)

CANONICAL_LOCALE_DEFAULTS: Final[dict[str, str]] = {
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
}


class EnvPolicyError(Exception):
    """Raised when an input environment mapping violates UTF-8 or type safety policy."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _assert_clean_text(value: object, *, field: str) -> str:
    if not isinstance(value, str):
        raise EnvPolicyError(
            f"Environment {field} must be a string",
            code="INVALID_ENV_VALUE",
        )
    for ch in value:
        code_point = ord(ch)
        if 0xD800 <= code_point <= 0xDFFF:
            raise EnvPolicyError(
                f"UTF-16 lone surrogate U+{code_point:04X} rejected in environment {field}",
                code="INVALID_UTF8_SURROGATE",
            )
    if "\x00" in value:
        raise EnvPolicyError(
            f"NUL byte rejected in environment {field}",
            code="INVALID_ENV_VALUE",
        )
    return value


def sanitize_subprocess_env(
    env: Mapping[str, str],
    *,
    extra_allowed_keys: frozenset[str] = frozenset(),
) -> dict[str, str]:
    """Return a clean subprocess environment containing only safe allowlisted variables."""
    if not isinstance(env, Mapping):
        raise EnvPolicyError("Environment input must be a mapping", code="INVALID_ENV_VALUE")

    for extra_key in extra_allowed_keys:
        _assert_clean_text(extra_key, field="extra_allowed_key")

    effective_allowlist = (DEFAULT_ALLOWED_KEYS | extra_allowed_keys) - DANGEROUS_LOADER_VARS
    sanitized: dict[str, str] = {}

    for raw_key, raw_value in env.items():
        key = _assert_clean_text(raw_key, field="key")
        value = _assert_clean_text(raw_value, field=f"value({key})")
        if key in DANGEROUS_LOADER_VARS or key not in effective_allowlist:
            continue
        sanitized[key] = value

    for locale_key, default_val in CANONICAL_LOCALE_DEFAULTS.items():
        if not sanitized.get(locale_key):
            sanitized[locale_key] = default_val

    return sanitized
