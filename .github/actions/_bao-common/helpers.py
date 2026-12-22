"""Shared helper routines for OpenBao composite GitHub Actions.

Runs with system Python 3 on consumer runners (standard library only).
Never prints secret values except as runner-consumed ::add-mask:: lines
captured to a vetted file by the calling shell script.
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import sys
from pathlib import Path

_ADDR_RE = re.compile(r"^https://[A-Za-z0-9.-]+$")
_RESOLVE_RE = re.compile(r"^--resolve [A-Za-z0-9.-]+:443:(\[[0-9A-Fa-f:.]+\]|[0-9.]+)$")
_KEY_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_TOKEN_NAME_RE = re.compile(r"^[A-Za-z0-9_.:/-]+$")
_DENIAL_ERRORS = (OSError, ValueError, RecursionError)
_PARSE_ERRORS = (OSError, ValueError, KeyError, TypeError)


def _is_printable_ascii_token(value: object) -> bool:
    return isinstance(value, str) and bool(value) and all(32 < ord(ch) <= 126 for ch in value)


def _exportable_name(name: str) -> bool:
    return (
        _KEY_RE.fullmatch(name) is not None
        and not name.startswith(("GITHUB_", "RUNNER_", "ACTIONS_"))
        and name != "NODE_OPTIONS"
    )


def _escape_mask(line: str) -> str:
    return line.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _emit_masks(value: str) -> None:
    for line in value.splitlines():
        if line.strip():
            print(f"::add-mask::{_escape_mask(line)}")


def _write_env_export(handle, name: str, value: str) -> None:
    delimiter = "BAO_" + secrets.token_hex(16)
    lines = set(value.splitlines())
    while delimiter in lines:
        delimiter = "BAO_" + secrets.token_hex(16)
    handle.write(f"{name}<<{delimiter}\n{value}\n{delimiter}\n")


def _validate_token_file_path(raw_path: str) -> Path:
    runner_temp_raw = os.environ.get("RUNNER_TEMP", "")
    if not runner_temp_raw or not raw_path:
        raise ValueError("missing RUNNER_TEMP or token-file path")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_path):
        raise ValueError("control character in token-file path")

    runner_temp = Path(runner_temp_raw)
    if not runner_temp.is_dir():
        raise ValueError("RUNNER_TEMP is not a directory")
    base = runner_temp.resolve(strict=True)

    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = base / candidate
    if ".." in candidate.parts:
        raise ValueError("path traversal in token-file path")

    # Walk from base down to candidate rejecting any symlink component.
    resolved_parent = candidate.parent.resolve(strict=False)
    if resolved_parent != base and not resolved_parent.is_relative_to(base):
        raise ValueError("token-file escapes RUNNER_TEMP")

    rel_parts = resolved_parent.relative_to(base).parts
    probe = base
    for part in rel_parts:
        probe = probe / part
        if probe.is_symlink():
            raise ValueError("symlink component in token-file parent")

    target = resolved_parent / candidate.name
    if target == base:
        raise ValueError("token-file cannot be RUNNER_TEMP itself")
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise ValueError("token-file is a symlink or non-regular file")
    return target


def _cmd_login_body(args: list[str]) -> None:
    if len(args) != 2:
        raise ValueError("expected <jwt.json> <login.json>")
    src, dst = args
    with open(src, encoding="utf-8") as response:
        jwt = json.load(response)["value"]
    if not _is_printable_ascii_token(jwt):
        raise ValueError("invalid JWT")
    role = os.environ["BAO_ROLE"]
    with open(dst, "x", encoding="utf-8") as request:
        json.dump({"role": role, "jwt": jwt}, request)


def _cmd_session_config(args: list[str]) -> None:
    if len(args) != 2:
        raise ValueError("expected <auth.json> <session.curl>")
    src, dst = args
    with open(src, encoding="utf-8") as response:
        token = json.load(response)["auth"]["client_token"]
    if not _is_printable_ascii_token(token):
        raise ValueError("invalid OpenBao client token")
    # The private directory and umask protect the file at creation.
    # For printable ASCII, JSON quoting escapes only quotes and backslashes.
    with open(dst, "x", encoding="ascii") as config:
        config.write("header = " + json.dumps("X-Vault-Token: " + token) + "\n")


def _cmd_check_denial(args: list[str]) -> None:
    if len(args) != 1:
        raise ValueError("expected <denial.json>")
    try:
        with open(args[0], "rb") as response:
            body = response.read(4097)
        if len(body) > 4096 or json.loads(body, object_pairs_hook=list) not in (
            [("errors", ["permission denied"])],
            [("errors", ["1 error occurred:\n\t* permission denied\n\n"])],
        ):
            raise ValueError()
    except _DENIAL_ERRORS:
        raise SystemExit("::error::OpenBao denial response was not a policy denial") from None


def _cmd_write_token_file(args: list[str]) -> None:
    if len(args) != 2:
        raise ValueError("expected <auth.json> <token-file>")
    src, raw_dst = args
    bao_addr = os.environ.get("BAO_ADDR", "")
    bao_resolve = os.environ.get("BAO_RESOLVE", "")
    if not _ADDR_RE.fullmatch(bao_addr):
        raise ValueError("invalid BAO_ADDR")
    if bao_resolve and not _RESOLVE_RE.fullmatch(bao_resolve):
        raise ValueError("invalid BAO_RESOLVE")

    target = _validate_token_file_path(raw_dst)
    with open(src, encoding="utf-8") as response:
        token = json.load(response)["auth"]["client_token"]
    if not _is_printable_ascii_token(token):
        raise ValueError("invalid OpenBao client token")

    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(target, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
        handle = os.fdopen(fd, "w", encoding="utf-8")
    except Exception:
        os.close(fd)
        raise
    with handle:
        json.dump(
            {
                "bao_addr": bao_addr,
                "bao_resolve": bao_resolve,
                "client_token": token,
            },
            handle,
        )
        handle.write("\n")


def _cmd_validate_token_path(args: list[str]) -> None:
    if len(args) != 1:
        raise ValueError("expected <token-file>")
    print(_validate_token_file_path(args[0]))


def _cmd_revoke_session_config(args: list[str]) -> None:
    if len(args) != 3:
        raise ValueError("expected <token-file> <session.curl> <meta.out>")
    raw_src, session_dst, meta_dst = args
    target = _validate_token_file_path(raw_src)
    with open(target, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise TypeError("token-file JSON must be an object")
    bao_addr = data.get("bao_addr", "")
    bao_resolve = data.get("bao_resolve", "")
    token = data.get("client_token", "")
    if not isinstance(bao_addr, str) or not _ADDR_RE.fullmatch(bao_addr):
        raise ValueError("invalid bao_addr in token-file")
    if not isinstance(bao_resolve, str) or (bao_resolve and not _RESOLVE_RE.fullmatch(bao_resolve)):
        raise ValueError("invalid bao_resolve in token-file")
    if not _is_printable_ascii_token(token):
        raise ValueError("invalid client_token in token-file")

    with open(session_dst, "x", encoding="ascii") as config:
        config.write("header = " + json.dumps("X-Vault-Token: " + token) + "\n")
    with open(meta_dst, "x", encoding="ascii") as meta:
        meta.write(f"{bao_addr}\n{bao_resolve}\n")


def _cmd_export_kv(args: list[str]) -> None:
    if args:
        raise ValueError("unexpected arguments")
    try:
        with open(os.environ["BAO_KV_FILE"], encoding="utf-8") as response:
            data = json.load(response)["data"]["data"]
        if not isinstance(data, dict):
            raise TypeError()
    except _PARSE_ERRORS:
        raise SystemExit("secret reader received an invalid KV response") from None

    exports: list[tuple[str, str]] = []
    seen: set[str] = set()
    for key, val in data.items():
        name = key.upper().replace("-", "_")
        if not _exportable_name(name) or name in seen:
            raise SystemExit("secret reader received invalid environment keys")
        seen.add(name)
        exports.append((name, str(val)))

    names: list[str] = []
    with open(os.environ["BAO_ENV_EXPORTS"], "w", encoding="utf-8") as env:
        for name, val in exports:
            _emit_masks(val)
            names.append(name)
            _write_env_export(env, name, val)
    with open(os.environ["BAO_KEYS_OUTPUT"], "w", encoding="utf-8") as out:
        out.write("keys=" + " ".join(names) + "\n")
    with open(os.environ["BAO_SUMMARY"], "w", encoding="utf-8") as summary:
        summary.write(f"read {len(names)} key(s): {' '.join(names)}\n")


def _cmd_export_cloudflare(args: list[str]) -> None:
    if args:
        raise ValueError("unexpected arguments")
    try:
        with open(os.environ["BAO_CF_FILE"], encoding="utf-8") as response:
            payload = json.load(response)
        data = payload["data"]
        if not isinstance(data, dict):
            raise TypeError()
    except _PARSE_ERRORS:
        raise SystemExit("Cloudflare token minter received an invalid response") from None

    token = data.get("token")
    if not isinstance(token, str) or not token.strip():
        raise SystemExit("Cloudflare token minter response missing token")

    exports: list[tuple[str, str, bool]] = [("CLOUDFLARE_API_TOKEN", token, True)]

    r2_key = data.get("r2_access_key_id")
    r2_secret = data.get("r2_secret_access_key")
    if r2_key is not None or r2_secret is not None:
        if not (
            isinstance(r2_key, str)
            and r2_key.strip()
            and isinstance(r2_secret, str)
            and r2_secret.strip()
        ):
            raise SystemExit("Cloudflare token minter received incomplete R2 credentials")
        exports.append(("R2_ACCESS_KEY_ID", r2_key, True))
        exports.append(("R2_SECRET_ACCESS_KEY", r2_secret, True))

    r2_endpoint = data.get("r2_endpoint")
    if r2_endpoint is not None and r2_endpoint != "":
        if not isinstance(r2_endpoint, str) or not _ADDR_RE.fullmatch(r2_endpoint):
            raise SystemExit("Cloudflare token minter received invalid r2_endpoint")
        exports.append(("AWS_ENDPOINT_URL_S3", r2_endpoint, False))

    token_name = data.get("token_name", "")
    if token_name and (not isinstance(token_name, str) or not _TOKEN_NAME_RE.fullmatch(token_name)):
        raise SystemExit("Cloudflare token minter received invalid token_name")

    names: list[str] = []
    with open(os.environ["BAO_ENV_EXPORTS"], "w", encoding="utf-8") as env:
        for name, val, should_mask in exports:
            if should_mask:
                _emit_masks(val)
            names.append(name)
            _write_env_export(env, name, val)

    with open(os.environ["BAO_CF_OUTPUT"], "w", encoding="utf-8") as out:
        if token_name:
            out.write(f"token-name={token_name}\n")

    with open(os.environ["BAO_SUMMARY"], "w", encoding="utf-8") as summary:
        suffix = f" ({token_name})" if token_name else ""
        summary.write(f"minted Cloudflare credentials{suffix}: {' '.join(names)}\n")


def _telemetry_exports(data: dict, token: str) -> dict[str, str]:
    otlp_url = data.get("otlp_url")
    otlp_user = data.get("otlp_username")
    loki_user = data.get("loki_username")
    if (
        not _is_printable_ascii_token(otlp_url)
        or not otlp_url.startswith("https://")
        or not _is_printable_ascii_token(otlp_user)
        or not _is_printable_ascii_token(loki_user)
    ):
        raise SystemExit("Grafana token minter response missing telemetry endpoints")
    basic = base64.b64encode(f"{otlp_user}:{token}".encode()).decode()
    # Not OTEL_EXPORTER_OTLP_*: docker, buildx and others would start to export on their own.
    return {
        "GRAFANA_OTLP_ENDPOINT": otlp_url,
        "GRAFANA_OTLP_HEADERS": f"Authorization=Basic {basic}",
        "GRAFANA_OTLP_USER": otlp_user,
        "GRAFANA_LOKI_USER": loki_user,
    }


def _cmd_export_grafana(args: list[str]) -> None:
    if args:
        raise ValueError("unexpected arguments")
    env_name = os.environ.get("BAO_EXPORT_NAME", "")
    if not _exportable_name(env_name):
        raise SystemExit("Grafana token minter received an invalid env-name")
    try:
        with open(os.environ["BAO_GRAFANA_FILE"], encoding="utf-8") as response:
            data = json.load(response)["data"]
        if not isinstance(data, dict):
            raise TypeError()
    except _PARSE_ERRORS:
        raise SystemExit("Grafana token minter received an invalid response") from None

    token = data.get("token")
    if not _is_printable_ascii_token(token):
        raise SystemExit("Grafana token minter response missing token")
    token_name = data.get("token_name", "")
    if token_name and (not isinstance(token_name, str) or not _TOKEN_NAME_RE.fullmatch(token_name)):
        raise SystemExit("Grafana token minter received invalid token_name")

    telemetry = os.environ.get("BAO_GRAFANA_TELEMETRY") == "true"
    exports = _telemetry_exports(data, token) if telemetry else {}
    if env_name in exports:
        raise SystemExit("Grafana token minter env-name collides with a telemetry variable")

    with open(os.environ["BAO_ENV_EXPORTS"], "w", encoding="utf-8") as env:
        _emit_masks(token)
        _write_env_export(env, env_name, token)
        for name, value in exports.items():
            _emit_masks(value)
            _write_env_export(env, name, value)
        if exports:
            _emit_masks(exports["GRAFANA_OTLP_HEADERS"].rpartition(" ")[2])
    with open(os.environ["BAO_GRAFANA_OUTPUT"], "w", encoding="utf-8") as out:
        if token_name:
            out.write(f"token-name={token_name}\n")
    with open(os.environ["BAO_SUMMARY"], "w", encoding="utf-8") as summary:
        suffix = f" ({token_name})" if token_name else ""
        summary.write(f"leased a Grafana token{suffix}: {env_name}\n")


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        raise SystemExit("missing helper subcommand")
    cmd, rest = argv[1], argv[2:]
    handlers = {
        "login-body": _cmd_login_body,
        "session-config": _cmd_session_config,
        "check-denial": _cmd_check_denial,
        "write-token-file": _cmd_write_token_file,
        "validate-token-path": _cmd_validate_token_path,
        "revoke-session-config": _cmd_revoke_session_config,
        "export-kv": _cmd_export_kv,
        "export-cloudflare": _cmd_export_cloudflare,
        "export-grafana": _cmd_export_grafana,
    }
    handler = handlers.get(cmd)
    if handler is None:
        raise SystemExit(f"unknown helper subcommand: {cmd}")
    handler(rest)


if __name__ == "__main__":
    main(sys.argv)
