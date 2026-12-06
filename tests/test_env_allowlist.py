"""Unit tests for gatelab.env_allowlist."""

from __future__ import annotations

import pytest

from gatelab.env_allowlist import EnvPolicyError, sanitize_subprocess_env


def test_allows_only_strict_allowlist_and_applies_canonical_locale_defaults() -> None:
    caller_env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/home/runner",
        "TMPDIR": "/run/kanban/tmp",
        "CUSTOM_UNLISTED": "dropped",
    }
    snapshot = dict(caller_env)
    result = sanitize_subprocess_env(caller_env)

    assert caller_env == snapshot
    assert result == {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/home/runner",
        "TMPDIR": "/run/kanban/tmp",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }


def test_strips_dangerous_loader_variables_even_if_requested() -> None:
    caller_env = {
        "PATH": "/usr/bin",
        "LD_PRELOAD": "/tmp/evil.so",
        "PYTHONPATH": "/tmp/hijack",
        "BASH_ENV": "/tmp/rc.sh",
        "NODE_OPTIONS": "--require /tmp/hook.js",
        "AWS_SECRET_ACCESS_KEY": "secret",
    }
    result = sanitize_subprocess_env(
        caller_env,
        extra_allowed_keys=frozenset({"LD_PRELOAD", "PYTHONPATH", "SAFE_FEATURE_FLAG"}),
    )
    assert "LD_PRELOAD" not in result
    assert "PYTHONPATH" not in result
    assert "BASH_ENV" not in result
    assert "NODE_OPTIONS" not in result
    assert "AWS_SECRET_ACCESS_KEY" not in result
    assert result["LANG"] == "C.UTF-8"
    assert result["LC_ALL"] == "C.UTF-8"


def test_preserves_explicit_non_empty_locale_and_extra_allowed_key() -> None:
    caller_env = {
        "LANG": "en_US.UTF-8",
        "LC_ALL": "",
        "SAFE_FEATURE_FLAG": "1",
    }
    result = sanitize_subprocess_env(
        caller_env,
        extra_allowed_keys=frozenset({"SAFE_FEATURE_FLAG"}),
    )
    assert result == {
        "LANG": "en_US.UTF-8",
        "LC_ALL": "C.UTF-8",
        "SAFE_FEATURE_FLAG": "1",
    }


@pytest.mark.parametrize(
    "bad_env",
    [
        {"\ud800PATH": "/usr/bin"},
        {"UNLISTED_\udfff": "x"},
        {"PATH": "/usr/bin/\udc00"},
        {"LD_PRELOAD": "/tmp/\ud801evil.so"},
    ],
)
def test_rejects_utf16_lone_surrogates_in_all_keys_and_values(
    bad_env: dict[str, str],
) -> None:
    with pytest.raises(EnvPolicyError) as exc_info:
        sanitize_subprocess_env(bad_env)
    assert exc_info.value.code == "INVALID_UTF8_SURROGATE"


def test_rejects_nul_bytes_and_non_string_or_non_mapping_inputs() -> None:
    with pytest.raises(EnvPolicyError) as exc_nul:
        sanitize_subprocess_env({"PATH": "/usr/bin\x00/evil"})
    assert exc_nul.value.code == "INVALID_ENV_VALUE"

    with pytest.raises(EnvPolicyError) as exc_type:
        sanitize_subprocess_env({"PATH": 123})  # type: ignore[dict-item]
    assert exc_type.value.code == "INVALID_ENV_VALUE"

    with pytest.raises(EnvPolicyError) as exc_map:
        sanitize_subprocess_env([("PATH", "/usr/bin")])  # type: ignore[arg-type]
    assert exc_map.value.code == "INVALID_ENV_VALUE"
