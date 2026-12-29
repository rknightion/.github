#!/usr/bin/env bash
# Shared bash helpers for OpenBao composite GitHub Actions.
# Sourced by bao-secret, bao-cloudflare, bao-grafana and bao-revoke; never executed directly.

bao_resolve_route() {
  local host ip
  host=${BAO_ADDR#https://}
  LC_ALL=C # ASCII-only character classes in the checks below
  # The runner prints the job environment in the header of every later step, and BAO_RESOLVE holds
  # both parts of the route. Mask each part before the write. A value that is not a bare hostname
  # or an IP literal never reaches a workflow command.
  if [[ "$host" =~ ^[A-Za-z0-9.-]+$ ]]; then echo "::add-mask::${host}"; fi
  if [ "$JOIN_TAILNET" = "true" ]; then
    # We joined with --accept-dns=false, so MagicDNS will not resolve the
    # name. tailscaled's peer list does not depend on DNS.
    if ! ip=$(tailscale ip -4 openbao 2>/dev/null) || [ -z "$ip" ]; then
      echo '::error::could not resolve the OpenBao route'
      return 1
    fi
  elif [ -n "$RESOLVE_VIA" ]; then
    # Lookup failures and partial results are both rejected without
    # printing the resolver's diagnostics or the lookup target.
    if ! ip=$(getent hosts "$RESOLVE_VIA" 2>/dev/null | awk 'NR == 1 {print $1}') || [ -z "$ip" ]; then
      echo '::error::could not resolve the OpenBao route'
      return 1
    fi
  else
    echo "BAO_RESOLVE=" >> "$GITHUB_ENV"
    echo 'using ambient DNS for OpenBao'
    return 0
  fi
  # Both parts feed GITHUB_ENV, which parses one assignment per line: refuse
  # anything but a bare hostname and an IP literal, so no newline or extra
  # NAME=value pair can ride in on bao-addr, resolve-via or a lookup result.
  [[ "$host" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "::error::bao-addr is not a plain https://host address"; return 1; }
  [[ "$ip" =~ ^[0-9A-Fa-f:.]+$ ]] || { echo "::error::resolved address is not an IP literal"; return 1; }
  echo "::add-mask::${ip}"
  # curl wants an IPv6 address in brackets; an IPv4 address is written as is.
  case $ip in *:*) ip="[${ip}]" ;; esac
  echo "BAO_RESOLVE=--resolve ${host}:443:${ip}" >> "$GITHUB_ENV"
  echo 'pinned the OpenBao route'
}

# Portable curl wrapper: capturing status with -w works on every curl version
# (including older container builds that lack --fail-with-body).
# Sets global http_code; never prints response bodies.
bao_req() {
  local out=$1 what=$2
  shift 2
  # Ignore .curlrc: it could enable tracing or redirects for a request
  # that carries credentials.
  if ! http_code=$(curl -q -s --connect-timeout 10 --max-time 30 \
    -o "$out" -w '%{http_code}' "$@" 2>/dev/null); then
    echo "::error::${what} did not complete"
    return 1
  fi
  if [[ "$http_code" != 2[0-9][0-9] ]]; then
    echo "::error::${what} returned HTTP ${http_code}"
    return 1
  fi
}

# Authenticate via GitHub OIDC -> auth/gha/login and create $tmp/session.curl.
# When a third argument (token_file) is provided, persists the OpenBao session
# JSON to token_file (0600 inside $RUNNER_TEMP) immediately after login so a
# later if: always() bao-revoke still cleans up if the credential mint fails.
bao_oidc_login() {
  local tmp=$1 helpers=$2 token_file=${3:-}
  local session_config="$tmp/session.curl"
  # shellcheck disable=SC2086 # BAO_RESOLVE intentionally splits into --resolve <pin> with set -f active
  bao_req "$tmp/jwt.json" "the GitHub OIDC token request" \
    -H "Authorization: bearer ${ACTIONS_ID_TOKEN_REQUEST_TOKEN}" \
    "${ACTIONS_ID_TOKEN_REQUEST_URL}&audience=${BAO_ADDR}"
  if ! python3 "$helpers" login-body "$tmp/jwt.json" "$tmp/login.json" >/dev/null 2>&1; then
    echo '::error::could not prepare the OpenBao login request'
    return 1
  fi
  # shellcheck disable=SC2086
  bao_req "$tmp/auth.json" "auth/gha/login" \
    ${BAO_RESOLVE} -X POST "${BAO_ADDR}/v1/auth/gha/login" \
    -H 'Content-Type: application/json' --data-binary @"$tmp/login.json"

  if [ -n "$token_file" ]; then
    if ! python3 "$helpers" write-token-file "$tmp/auth.json" "$token_file" >/dev/null 2>&1; then
      echo '::error::could not persist the OpenBao token file'
      return 1
    fi
  fi

  if ! python3 "$helpers" session-config "$tmp/auth.json" "$session_config" >/dev/null 2>&1; then
    echo '::error::could not prepare the OpenBao session'
    return 1
  fi
  rm -f -- "$tmp/jwt.json" "$tmp/login.json" "$tmp/auth.json"
}

# Vet every captured ::add-mask:: line before emitting stdout or exporting env vars.
bao_emit_vetted_exports() {
  local masks_file=$1 env_exports=$2 outputs_file=$3 summary_file=$4
  local stray
  stray=$(grep -cv '^::add-mask::.' "$masks_file" || true)
  if [ "${stray:-0}" -ne 0 ]; then
    echo "::error::secret reader produced ${stray} unexpected output line(s); refusing to emit them"
    return 1
  fi
  cat "$masks_file"
  cat "$env_exports" >> "$GITHUB_ENV"
  if [ -s "$outputs_file" ]; then
    cat "$outputs_file" >> "$GITHUB_OUTPUT"
  fi
  cat "$summary_file"
}
