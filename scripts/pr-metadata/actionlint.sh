#!/usr/bin/env bash
set -euo pipefail

# Match the pinned version and verified Linux checksums in .github/workflows/actionlint.yml.
arbitre_version="${ARBITRE_VERSION:-3.2.0}"
linux_amd64_sha256="${ARBITRE_LINUX_AMD64_SHA256:-6773f6aa86ec80d1a613f2b5e27e93ba54100581e36499bdffa4df9325d055f3}"
linux_arm64_sha256="${ARBITRE_LINUX_ARM64_SHA256:-3e2674a588bcec47047b0a722b144e0712b04f93f629ad6ee4b0234356c37894}"
linux_amd64_bin_sha256="${ARBITRE_LINUX_AMD64_BIN_SHA256:-8426d63c5c2cb69fbe6409685f76f45595321d6850953b9fdd15175c10517065}"
linux_arm64_bin_sha256="${ARBITRE_LINUX_ARM64_BIN_SHA256:-b29687d486680c60fbd9157bacdbd12ceef3e4d36011541faefd18908561b64a}"

if [ "${RUNNER_OS}" != "Linux" ]; then
  printf 'arbitre fallback supports Linux only (os=%s arch=%s)\n' "${RUNNER_OS}" "${RUNNER_ARCH}" >&2
  exit 1
fi
case "${RUNNER_ARCH}" in
  X64)
    arch="amd64"
    expected_sha="${linux_amd64_sha256}"
    expected_bin_sha="${linux_amd64_bin_sha256}"
    ;;
  ARM64)
    arch="arm64"
    expected_sha="${linux_arm64_sha256}"
    expected_bin_sha="${linux_arm64_bin_sha256}"
    ;;
  *)
    printf 'arbitre fallback does not support arch=%s (os=%s)\n' "${RUNNER_ARCH}" "${RUNNER_OS}" >&2
    exit 1
    ;;
esac

arbitre_bin=""
if prebaked="$(command -v arbitre 2>/dev/null || true)" \
  && [ -n "${prebaked}" ] && [ -f "${prebaked}" ] && [ -x "${prebaked}" ] \
  && printf '%s  %s\n' "${expected_bin_sha}" "${prebaked}" | sha256sum --check --strict >/dev/null 2>&1; then
  installed_version="$("${prebaked}" --version 2>&1 | sed -n '1{s/^v//;p;}' || true)"
  if [ "${installed_version}" = "${arbitre_version}" ]; then
    printf 'Reusing verified pre-baked arbitre %s (%s)\n' "${installed_version}" "${prebaked}"
    arbitre_bin="${prebaked}"
  fi
fi

if [ -z "${arbitre_bin}" ]; then
  tools="$(mktemp -d "${RUNNER_TEMP:-/tmp}/pr-arbitre.XXXXXX")"
  trap 'rm -rf -- "${tools}"' EXIT
  archive="arbitre_${arbitre_version}_linux_${arch}.tar.gz"
  curl --retry 5 --retry-all-errors --retry-delay 2 --fail --show-error --silent --location \
    --output "${tools}/${archive}" \
    "https://github.com/jdx/arbitre/releases/download/v${arbitre_version}/${archive}"
  printf '%s  %s\n' "${expected_sha}" "${tools}/${archive}" | sha256sum --check --strict
  tar -xzf "${tools}/${archive}" -C "${tools}" arbitre
  printf '%s  %s\n' "${expected_bin_sha}" "${tools}/arbitre" | sha256sum --check --strict
  chmod 0755 "${tools}/arbitre"
  arbitre_bin="${tools}/arbitre"
fi

"${arbitre_bin}" --profile correctness --color=always
