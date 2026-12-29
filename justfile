# rknightion/.github — the task surface for this repo.
#
# `just check` is the full gate and is exactly what ci.yml enforces. Tool
# versions are pinned here; `just setup` installs them repo-locally into
# .tools/, which every recipe gets on PATH.

set shell := ["bash", "-euo", "pipefail", "-c"]

# renovate: datasource=github-releases depName=jdx/arbitre
arbitre_version := "3.2.0"
arbitre_linux_amd64_sha256 := "6773f6aa86ec80d1a613f2b5e27e93ba54100581e36499bdffa4df9325d055f3"
arbitre_linux_arm64_sha256 := "3e2674a588bcec47047b0a722b144e0712b04f93f629ad6ee4b0234356c37894"
arbitre_linux_amd64_bin_sha256 := "8426d63c5c2cb69fbe6409685f76f45595321d6850953b9fdd15175c10517065"
arbitre_linux_arm64_bin_sha256 := "b29687d486680c60fbd9157bacdbd12ceef3e4d36011541faefd18908561b64a"

# renovate: datasource=pypi depName=zizmor
zizmor_version := "1.33.1"

tools := justfile_directory() / ".tools"
zizmor_venv := tools / "python3.15-venv"
venv_bin := zizmor_venv / "bin"

export PATH := tools + ":" + venv_bin + ":" + env('PATH')

# show the task surface
default:
    @just --list

# install the pinned lint toolchain into .tools/ (idempotent, no sudo)
setup:
    @command -v curl >/dev/null || { echo "curl is required to install arbitre" >&2; exit 1; }
    @command -v tar >/dev/null || { echo "tar is required to install arbitre" >&2; exit 1; }
    @command -v shellcheck >/dev/null || { echo "shellcheck is required (brew install shellcheck / apt-get install -y shellcheck)" >&2; exit 1; }
    mkdir -p "{{ tools }}"
    @bash -euo pipefail -c ' \
      version="{{ arbitre_version }}"; \
      dest="{{ tools }}/arbitre"; \
      os="$(uname -s | tr "[:upper:]" "[:lower:]")"; \
      case "$(uname -m)" in \
        x86_64|amd64) arch="amd64" ;; \
        arm64|aarch64) arch="arm64" ;; \
        *) echo "unsupported architecture: $(uname -m)" >&2; exit 1 ;; \
      esac; \
      case "${os}:${arch}" in \
        linux:amd64) expected_sha="{{ arbitre_linux_amd64_sha256 }}"; expected_bin_sha="{{ arbitre_linux_amd64_bin_sha256 }}" ;; \
        linux:arm64) expected_sha="{{ arbitre_linux_arm64_sha256 }}"; expected_bin_sha="{{ arbitre_linux_arm64_bin_sha256 }}" ;; \
        darwin:amd64|darwin:arm64) expected_sha=""; expected_bin_sha="" ;; \
        *) echo "unsupported platform: ${os}/${arch}" >&2; exit 1 ;; \
      esac; \
      if [ -x "${dest}" ]; then \
        installed_version="$("${dest}" --version 2>&1 | sed -n "1{s/^v//;p;}" || true)"; \
        if [ "${installed_version}" = "${version}" ] && { [ -z "${expected_bin_sha}" ] || printf "%s  %s\n" "${expected_bin_sha}" "${dest}" | sha256sum --check --strict >/dev/null 2>&1; }; then \
          exit 0; \
        fi; \
      fi; \
      scratch="$(mktemp -d)"; \
      trap "rm -rf -- \"${scratch}\"" EXIT; \
      archive="arbitre_${version}_${os}_${arch}.tar.gz"; \
      base_url="https://github.com/jdx/arbitre/releases/download/v${version}"; \
      curl --retry 5 --retry-all-errors --retry-delay 2 --fail --show-error --silent --location --output "${scratch}/${archive}" "${base_url}/${archive}"; \
      if [ -n "${expected_sha}" ]; then \
        printf "%s  %s\n" "${expected_sha}" "${scratch}/${archive}" | sha256sum --check --strict; \
      elif command -v sha256sum >/dev/null 2>&1; then \
        curl --retry 5 --retry-all-errors --retry-delay 2 --fail --show-error --silent --location "${base_url}/arbitre_${version}_checksums.txt" | grep "  ${archive}\$" | (cd "${scratch}" && sha256sum --check --strict); \
      else \
        curl --retry 5 --retry-all-errors --retry-delay 2 --fail --show-error --silent --location "${base_url}/arbitre_${version}_checksums.txt" | grep "  ${archive}\$" | (cd "${scratch}" && shasum -a 256 -c -); \
      fi; \
      tar -xzf "${scratch}/${archive}" -C "${scratch}" arbitre; \
      if [ -n "${expected_bin_sha}" ]; then \
        printf "%s  %s\n" "${expected_bin_sha}" "${scratch}/arbitre" | sha256sum --check --strict; \
      fi; \
      install -m 0755 "${scratch}/arbitre" "${dest}"'
    test -x "{{ venv_bin }}/zizmor" || uv run --locked python -m venv "{{ zizmor_venv }}"
    "{{ venv_bin }}/pip" install --quiet --disable-pip-version-check "zizmor=={{ zizmor_version }}"
    @arbitre --version
    @zizmor --version

# format the justfile and Python sources in place
[group('check')]
fmt:
    just --fmt
    uv run --locked ruff format .

# verify formatting; never mutates
[group('check')]
[no-exit-message]
fmt-check:
    just --fmt --check
    uv run --locked ruff format --check . vended/workflow-policy/self-test

# lint Python, workflows, composite actions and shell scripts
[group('check')]
[no-exit-message]
lint:
    uv run --locked ruff check . vended/workflow-policy/self-test
    arbitre --profile correctness --color=always docs/workflow-policy/workflow-policy.yml .github/workflows/*.yml .github/actions/*/action.yml
    zizmor --no-exit-codes .github/workflows/ .github/actions/
    shellcheck $(git ls-files '*.sh')

# type-check Python sources without changing files
[group('check')]
[no-exit-message]
typecheck:
    uv run --locked ty check

# run the shell, Python, Node, vend and standalone privacy sweep tests
[group('check')]
[no-exit-message]
test:
    bash .github/actions/next-rc-tag/next-rc-tag_test.sh
    uv run --locked python -m unittest discover -s fleet -p 'test_*.py'
    uv run --locked python -m unittest discover -s .github/actions/bao-secret -p 'test_*.py'
    uv run --locked python -m unittest discover -s .github/actions/bao-cloudflare -p 'test_*.py'
    uv run --locked python -m unittest discover -s .github/actions/bao-grafana -p 'test_*.py'
    uv run --locked python -m unittest discover -s .github/actions/bao-revoke -p 'test_*.py'
    uv run --locked python -m unittest discover -s tests -p 'test_*.py'
    node --test scripts/ac-evidence/ac-evidence-check.test.mjs
    just vend-test
    uv run --locked python -m unittest discover -s vended/grafana/prune -p 'test_*.py'
    uv run --locked python -m unittest discover -s scripts/privacy -p 'test_*.py'
    uv run --locked python -I vended/privacy/sweep --self-test

# run vended sync tests (optionally select a test filename with -p)
[group('check')]
[no-exit-message]
vend-test *args:
    uv run --locked python -m unittest discover -s scripts/vend -p 'test_*.py' {{ args }}

# lint the vended skills, contributor guide and AGENTS block
[group('check')]
[no-exit-message]
check-vended:
    uv run --locked python scripts/vend/vend.py list >/dev/null
    uv run --locked python scripts/vend/check_skills.py

# report upstream commits newer than the adapted skills were compared with (network; never fails)
[group('check')]
vend-upstream:
    uv run --locked python scripts/vend/upstream_report.py

# pin the upstream skills in vended/upstream.lock.json at an upstream commit, then lint
[group('gen')]
[positional-arguments]
vend-resync sha *args:
    uv run --locked python scripts/vend/resync.py --sha "$@"
    uv run --locked python scripts/vend/check_skills.py

# refresh vended/DESIGN.md from the published Orbit design summary (network)
[group('gen')]
design-md-resync:
    curl -fsS --proto '=https' -o vended/DESIGN.md.new https://design.m7kni.io/DESIGN.md
    grep -qx 'name: m7kni' vended/DESIGN.md.new
    mv vended/DESIGN.md.new vended/DESIGN.md

# sweep the lines this branch adds for identifiers, addresses and credentials
[group('check')]
[no-exit-message]
privacy-sweep *args:
    uv run --locked python -I vended/privacy/sweep {{ args }}

# the full gate — exactly what ci.yml enforces
[group('check')]
check: fmt-check lint typecheck test check-vended

# GitHub issues and the rknightion Project; maintainers only (needs the tracker tools and credentials)
[group('tracker')]
[positional-arguments]
tracker *args:
    #!/usr/bin/env bash
    set -euo pipefail
    export TRACKER_REPO=rknightion/.github TRACKER_PROJECT_OWNER=rknightion TRACKER_PROJECT=7
    export TRACKER_ISSUE_IDENTITY=app TRACKER_PROJECT_IDENTITY=user
    exec tracker-with-token "$@"

# print the issue a legacy board id (GHC-0001) became
[group('tracker')]
issue id:
    TRACKER_REPO=rknightion/.github tracker legacy {{ quote(id) }}

# list every fleet caller of this repo's reusables (network + gh auth)
[group('dev')]
callers:
    gh search code --owner rknightion 'uses: rknightion/.github'

# remove the repo-local toolchain that `setup` installs
[group('dev')]
clean:
    rm -rf "{{ tools }}"
