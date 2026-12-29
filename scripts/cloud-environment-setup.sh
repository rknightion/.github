#!/usr/bin/env bash
# LOCAL AGENTS: If you are not a cloud agent, you MUST NOT execute this script.
# Manual environment setup for Codex and Claude Code cloud tasks.

set -euo pipefail

readonly ARBITRE_VERSION="3.2.0"
readonly ARBITRE_LINUX_AMD64_SHA256="6773f6aa86ec80d1a613f2b5e27e93ba54100581e36499bdffa4df9325d055f3"
readonly ARBITRE_LINUX_ARM64_SHA256="3e2674a588bcec47047b0a722b144e0712b04f93f629ad6ee4b0234356c37894"
readonly ARBITRE_LINUX_AMD64_BIN_SHA256="8426d63c5c2cb69fbe6409685f76f45595321d6850953b9fdd15175c10517065"
readonly ARBITRE_LINUX_ARM64_BIN_SHA256="b29687d486680c60fbd9157bacdbd12ceef3e4d36011541faefd18908561b64a"
readonly ZIZMOR_VERSION="1.33.1"
readonly LOCAL_BIN="${HOME}/.local/bin"

log() {
  printf 'cloud-setup: %s\n' "$*"
}

require() {
  if ! command -v "$1" >/dev/null 2>&1; then
    printf 'cloud-setup: required command not found: %s\n' "$1" >&2
    exit 1
  fi
}

version_is() {
  # Captured first: in a pipeline, a reader that leaves early can fail the writer.
  local output
  output="$("$1" --version 2>/dev/null)" || return 1
  grep -Eq "(^|[^0-9.])$2([^0-9.]|$)" <<<"${output%%$'\n'*}"
}

install_arbitre() {
  local arch expected_sha expected_bin_sha scratch archive
  case "$(uname -s):$(uname -m)" in
    Linux:x86_64 | Linux:amd64)
      arch="amd64"
      expected_sha="${ARBITRE_LINUX_AMD64_SHA256}"
      expected_bin_sha="${ARBITRE_LINUX_AMD64_BIN_SHA256}"
      ;;
    Linux:aarch64 | Linux:arm64)
      arch="arm64"
      expected_sha="${ARBITRE_LINUX_ARM64_SHA256}"
      expected_bin_sha="${ARBITRE_LINUX_ARM64_BIN_SHA256}"
      ;;
    *)
      printf 'cloud-setup: unsupported platform for arbitre: %s/%s\n' "$(uname -s)" "$(uname -m)" >&2
      exit 1
      ;;
  esac

  if [ -x "${LOCAL_BIN}/arbitre" ] \
    && version_is "${LOCAL_BIN}/arbitre" "${ARBITRE_VERSION}" \
    && printf '%s  %s\n' "${expected_bin_sha}" "${LOCAL_BIN}/arbitre" | sha256sum --check --strict >/dev/null 2>&1; then
    log "arbitre ${ARBITRE_VERSION} is already installed"
    return
  fi

  log "installing arbitre ${ARBITRE_VERSION} (linux/${arch})"
  scratch="$(mktemp -d)"
  # shellcheck disable=SC2064
  trap "rm -rf -- '${scratch}'; trap - RETURN" RETURN
  archive="arbitre_${ARBITRE_VERSION}_linux_${arch}.tar.gz"
  curl --retry 5 --retry-all-errors --retry-delay 2 --fail --show-error --silent --location \
    --output "${scratch}/${archive}" \
    "https://github.com/jdx/arbitre/releases/download/v${ARBITRE_VERSION}/${archive}"
  printf '%s  %s\n' "${expected_sha}" "${scratch}/${archive}" | sha256sum --check --strict
  tar -xzf "${scratch}/${archive}" -C "${scratch}" arbitre
  printf '%s  %s\n' "${expected_bin_sha}" "${scratch}/arbitre" | sha256sum --check --strict
  install -m 0755 "${scratch}/arbitre" "${LOCAL_BIN}/arbitre"
}

install_zizmor() {
  if [ -x "${LOCAL_BIN}/zizmor" ] && version_is "${LOCAL_BIN}/zizmor" "${ZIZMOR_VERSION}"; then
    log "zizmor ${ZIZMOR_VERSION} is already installed"
    return
  fi

  log "installing zizmor ${ZIZMOR_VERSION}"
  python3 -m pip install --user --upgrade "zizmor==${ZIZMOR_VERSION}"
}

persist_path() {
  # The literal variables must expand in the later agent shell, not during setup.
  # shellcheck disable=SC2016
  local path_line='export PATH="$HOME/.local/bin:$PATH"'
  touch "${HOME}/.bashrc"
  if ! grep -Fqx "${path_line}" "${HOME}/.bashrc"; then
    printf '\n# Tools installed by the cloud environment setup script.\n%s\n' "${path_line}" >>"${HOME}/.bashrc"
  fi
  export PATH="${LOCAL_BIN}:${PATH}"
}

main() {
  require curl
  require grep
  require python3
  require sha256sum
  require tar

  mkdir -p "${LOCAL_BIN}"
  install_arbitre
  install_zizmor
  persist_path

  version_is "${LOCAL_BIN}/arbitre" "${ARBITRE_VERSION}"
  version_is "${LOCAL_BIN}/zizmor" "${ZIZMOR_VERSION}"
  log "ready: arbitre and zizmor are available"
}

main "$@"
