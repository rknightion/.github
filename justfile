# rknightion/.github — the task surface for this repo.
#
# `just check` is the full gate and is exactly what ci.yml enforces. Tool
# versions are pinned here; `just setup` installs them repo-locally into
# .tools/, which every recipe gets on PATH.

set shell := ["bash", "-euo", "pipefail", "-c"]

# renovate: datasource=github-releases depName=rhysd/actionlint
actionlint_version := "1.7.12"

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
    @command -v go >/dev/null || { echo "go is required to install actionlint" >&2; exit 1; }
    @command -v shellcheck >/dev/null || { echo "shellcheck is required (brew install shellcheck / apt-get install -y shellcheck)" >&2; exit 1; }
    mkdir -p "{{ tools }}"
    GOBIN="{{ tools }}" go install github.com/rhysd/actionlint/cmd/actionlint@v{{ actionlint_version }}
    test -x "{{ venv_bin }}/zizmor" || uv run --locked python -m venv "{{ zizmor_venv }}"
    "{{ venv_bin }}/pip" install --quiet --disable-pip-version-check "zizmor=={{ zizmor_version }}"
    @actionlint --version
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
    actionlint -color docs/workflow-policy/workflow-policy.yml .github/workflows/*.yml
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
