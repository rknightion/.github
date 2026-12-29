# rknightion/.github — contributor and agent instructions

Claude Code and Codex both read this file; `CLAUDE.md` is a one-line import of it, so the two cannot
drift apart. Edit this file, not that one.

## What this repo is

A **hub**. Reusable workflows (`.github/workflows/`) and composite actions (`.github/actions/`) that
other repositories call instead of copying workflow bodies, so security and CI
policy is edited in one place. Nothing here is an application; the deliverable is configuration that
executes in someone else's CI, sometimes holding someone else's credentials.

**Consumers pin by SHA.** A fix reaches a caller only when that caller bumps its pin, so there is no
moment at which the fleet is uniformly fixed. Treat every change as a fleet change and find the
callers rather than reasoning about them:

```bash
gh search code --owner rknightion 'uses: rknightion/.github'
```

The `binaries` reusable reads Go from the caller's `go.mod` by default; an explicit
`go-version` input overrides it. This hub does not pin a fleet Go or Node runtime.
Renovate regex managers use `extractVersionTemplate` for a fixed extraction expression;
`extractVersion` is a capture group, not a supported custom-manager config field.

The `actionlint.yml` reusable (keeping its filename, job ID `actionlint`, and display name
`Run actionlint` for caller and ruleset compatibility) runs pinned `jdx/arbitre` with
`--profile correctness`. It supports `ubuntu-26.04`, `ubuntu-26.04-arm`, `job.workflow_sha`,
and parallel steps natively, reuses a verified pre-baked `arbitre` when both its binary
SHA-256 and version match, and falls back to downloading the verified Linux `X64` or `ARM64`
release tarball. Caller `.github/arbitre.yaml` and `.github/actionlint.yaml` configuration
remains in effect.

## Gate

```bash
just check
```

`fmt-check` + `lint` (Ruff, arbitre, zizmor, shellcheck) + `typecheck` (ty) +
`test` (shell, Python, Node and the privacy sweep) + `check-vended`. Run `uv sync --locked`
with Python 3.15 before the first gate run or after a lockfile update. `just setup` installs
pinned arbitre and zizmor into `.tools/`; it is idempotent.

`ci.yml` sets up the locked Python 3.15 project, then runs the same `just check`. It separately
dogfoods the `actionlint` and `zizmor` reusables against this repo so those reusables get tested at all. The `codeql` reusable runs from `codeql-self.yml` on push to main and weekly, never on
a pull request, so it is not in `ci-success`. `ci-success` is the single required status check. CodeQL's query policy is
embedded in the pinned reusable; do not restore a mutable cross-repository `config-file: ...@main` reference.

`ci.yml` also dogfoods the `changes` classifier by `./` path (`docs/changes/README.md`): a pin(self)
pull request that only moves hub reusable workflow pins, or a release pull request, skips the `just`
job; actionlint, zizmor, privacy-sweep and `ci-success` always run, and `ci-success` fails when
`changes` gave no verdict.

zizmor fails a pull request on any finding: the `ci.yml` call passes `enforce: true`. The local `just lint`
recipe still passes `--no-exit-codes`; treat its output as findings to fix, not as a pass.

A Linux binary is not executed on macOS and a composite action's behaviour on a consumer's runner is
not observable from here — so when a change executes in CI, name the run that will prove it.

The container publisher installs its pinned Trivy binary directly from GitHub release assets and
verifies the selected archive against that release's checksums before extraction. The pin lives in
the reusable because its checkout belongs to the consumer. Keep both native runner architectures
covered, reject ambiguous or missing checksums, and retain the scanner action's enforced gate with
its own installer disabled. Tests execute the embedded installation shell with synthetic assets.

The publisher's build job labels `org.opencontainers.image.revision` with `git rev-parse HEAD` of its
own checkout and reads the label back from the built image config before any push. metadata-action
stays on its default workflow context, which reports the triggering workflow's SHA: its git context
infers a ref from a detached HEAD and can throw on the SHA checkouts `checkout-ref` exists for, and
it would change the version label. The licences label comes from the repository API at run time
unless the caller passes `image-licenses` (an SPDX expression, or `dockerfile` to keep the
checked-out Dockerfile's own `LABEL`).

The publisher passes a dated `BUILDKIT_SANDBOX_HOSTNAME` build argument, which is part of BuildKit's
cache key for every `RUN` step. The first build of a UTC day therefore reruns them (OS package
upgrades included) and later builds that day use the registry cache. Keep it after the caller's
`build-args`, because the last value wins. A build outside the publisher that reads
`buildcache-<platform>` must pass the same value or its `RUN` steps miss the cache.
`tests/test_run_layer_refresh.py` checks the value; the layer rerun itself needs a real buildx.

The publisher retries `oras cp` of the scanned digest and `helm push` of the chart, with a bounded
backoff and a warning per retry: GHCR can answer 404 for a manifest it has just accepted, and
`oras cp` reads the pushed manifest back. Both pushes are content-addressed, so a repeat is
idempotent. `tests/test_registry_retry.py` runs both step shells against failing fakes.

Before writing a moving branch tag, the publisher's `merge` job inspects the currently published
branch tag's `org.opencontainers.image.revision` and compares it against the build's verified
revision via the GitHub Compare API. If the published image is already newer, the moving branch tag
(and any edge snapshot Helm chart) is skipped while commit SHA tags, independent version tags,
normal retries and input-equivalent drift continue to publish. `tests/test_branch_tag_freshness.py`
runs the embedded publish shell against a stateful fake registry and real Git history.

## Releases

The hub releases itself: release-please keeps the release PR and `self-arm-automerge.yml` arms it for
auto-merge once a day, at the 06:00 UTC run, if one is open. Each release opens a bump pull request in
every caller, so they are batched. To release at once, use the `security` scope (`fix(security): ...`)
for a security change, add the `release: ready` label to the release PR, or dispatch
`self-arm-automerge`. The arming job reads the scope from the release notes
(`tests/test_release_cadence.py` checks). Do not hide a section in `release-please-config.json`.

A merge made with `GITHUB_TOKEN` starts no push workflow, so release-please never sees the release
commit. `self-arm-automerge` dispatches release-please for a merged release PR still labelled
`autorelease: pending`, which is what tags it: its `arm` job after arming, and its `tag` job when
`ci` passes on an armed release PR (it follows `ci` by that `name:`).

For product repositories, `auto-rc` cuts no candidate when everything since the last tag is under
`.github/` or the Renovate config, and none within `rc-min-interval-minutes` (default 360) of the
last candidate for the same pending version unless a feat, fix or breaking commit landed since. A
`workflow_dispatch` run skips both rules. `container-publish` gives release candidates (`-rc.` tags)
and edge builds a light Trivy scope: linux/amd64 only, gating on fixable findings, with the SARIF
still carrying the unfixed ones. A caller that sets `trivy-scan-all-platforms: true` gets that
light scan, SARIF upload and gate on every platform. Stable releases, pull requests and merge-queue
builds keep the full scan on both platforms.

## Task interface

This repo's task surface is a `justfile`. Discover it, don't guess it:

    just --list                        # human-readable
    just --dump --dump-format json     # machine-readable
    just --show <recipe>               # what a recipe actually runs

- `just check` is the full gate and is exactly what CI enforces. It must pass before you commit.
- Prefer `just <recipe>` over the underlying tool. If you are typing `arbitre` or `actionlint`,
  you want `just lint`.
- Run `just` with stdin from /dev/null. Recipes marked `[confirm]` are destructive — stop and ask
  before running one; never pass `--yes` or `JUST_YES=1`.
- If a task you need does not exist, add a recipe with a `#` doc comment and a `[group(...)]` rather
  than running a bare command.
- `scripts/cloud-environment-setup.sh` has deliberately **no** recipe. It is the cloud-environment
  setup phase's entry point and local agents must not run it.

## Checks

- Run `just fmt-check check-vended </dev/null` for a fast check.
- Run `just check </dev/null` for the full local gate. Review zizmor findings
  even if the local lint command exits successfully.
- Use hosted runs to validate reusable workflows, Linux and macOS binaries,
  and the authenticated broker or publishing paths. Local tests use fixtures.

## Tracking work

- Use GitHub issues and labels. Keep one status and claim from `ready` with a public session id
  and UTC time. Only maintainers and authorised agents label or close work. Leave the bot-owned
  Dependency Dashboard (#3) and Release train status issue (#52) alone.
- Put `Refs #N`, `Task: none, <reason>` or `Closes #N` on its own line. Closing requires
  `Evidence: <command and result>` or the [acceptance table](docs/ac-evidence/README.md).
  For changes to `.github/workflows/` or `.github/actions/`, omit closing keywords from the body
  and squash message. Use `Refs #N` or `Task: none, <reason>` and close by hand with caller evidence.
- Keep the hub's pull request template under `docs/ac-evidence/`. A root template becomes the
  default for every repository. Keep the managed section identical to `vended/pull-request-block.md`.
- Keep names, addresses, handles, account ids and other real identifiers out of public history,
  including issue text and sweep rules. Use synthetic examples.
- `just issue <ID>` resolves old board ids using `.github/tracker/id-map.json`. Closed
  pre-tracker history lives under `.github/tracker/history/`.
