# rknightion/.github

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/rknightion/.github/badge)](https://scorecard.dev/viewer/?uri=github.com/rknightion/.github)

Reusable GitHub Actions workflows and composite actions for the rknightion open-source
repositories. They cover CI, code scanning, container builds and releases.

To call a workflow, start with the [caller examples](#example-caller) and check the
[workflow inputs](.github/workflows/) for the jobs you need. For individual steps such as
setting up Go or uv, see the [composite actions](.github/actions/).

## Task surface

```bash
just --list     # every task in this repo
just setup      # install the pinned arbitre + zizmor into .tools/
just check      # the full gate — exactly what ci.yml enforces
```

## Cloud agent environments

Codex and Claude Code cloud tasks use one manual setup script so they can work with
this repository's GitHub issue tracker and run the same local validation gates as
contributors:

> [!IMPORTANT]
> This script is only for a cloud environment's setup phase. Local agents must not
> execute it.

```bash
bash scripts/cloud-environment-setup.sh
```

* **Codex:** turn off automatic setup and enter the command above in
  [Codex environment settings](https://chatgpt.com/codex/settings/environments).
* **Claude Code:** enter the same command in the **Setup script** field of the cloud
  environment selector at [claude.ai/code](https://claude.ai/code). Network access
  should be set to **Trusted** by default. The setup requires PyPI and
  github.com (for verified `arbitre` release downloads); document an exception
  only when an additional domain is needed.
  Keep the setup under Claude's five-minute limit.

The script installs pinned versions of `arbitre` (verified by archive and binary
SHA-256) and `zizmor` under
`~/.local/bin`, adds that directory to `PATH` through `~/.bashrc` for the later agent
phase, verifies each tool, and can be safely run again when rebuilding an environment.
It retrieves packages only through PyPI and GitHub Releases.

## Grafana Assistant sandbox image

[Grafana Assistant](https://grafana.com/docs/grafana-cloud/platform/grafana-assistant/configure/custom-sandbox-images/)
builds a coding sandbox image for each connected repository from that repository's
`.grafana/Dockerfile`. One Dockerfile serves the whole fleet: `vended/grafana/Dockerfile`, vended
to every enrolled repository. It extends Grafana's base image and copies in the toolchains from
`ghcr.io/rknightion/assistant-sandbox-tools` (built from `sandbox/Dockerfile` by
`.github/workflows/sandbox-image.yml`, linux/arm64), so the pinned Go, Python, Helm, OpenTofu,
Terraform, TFLint, kubectl and arbitre do not depend on what Alpine packages. Node, pnpm, just and
shellcheck come from Alpine. Each repository's own gate tools are installed by its `justfile` on
first use. This repository carries its own copy at `.grafana/Dockerfile`, which
`tests/test_grafana_dockerfile.py` keeps identical to the vended one, and a repository receives the
vended one when its `vended/manifest.json` entry sets `"grafana_sandbox": true`.

A toolchain bump is a Renovate pull request against `sandbox/Dockerfile`. Merging it publishes a new
image; Renovate then bumps the digest in `vended/grafana/Dockerfile`, and vend-sync carries that to
every repository, where Grafana rebuilds on its daily check.

## Reusable workflows (`.github/workflows/`)

Callers pin each workflow to a release commit SHA. A change here takes effect in a
caller when that repository updates its pin. Renovate keeps action versions current
(`helpers:pinGitHubActionDigests`).

| Workflow | Purpose |
|---|---|
| `codeql.yml` | CodeQL Advanced code scanning. `languages` selects the matrix; optional `ref`, `category-suffix`, `fail-on-security-severity`, and `extra-paths-ignore` (JSON array of additional `paths-ignore` globs appended to the shared defaults) inputs support pinned publication gates and repo exclusions. The pinned reusable owns the configuration, query selection, and default path exclusions; the CodeQL bundle and evolving `security-extended` suite remain upstream inputs. |
| `zizmor.yml` | GitHub Actions security audit. Same-repo runs upload SARIF; fork PRs use annotations, so the scan still gates without forbidden Security-tab writes. |
| `ac-evidence.yml` | Pull request check `Acceptance evidence`: a PR that closes an issue must show an `Evidence:` line or one evidence row per acceptance criterion; the checker runs from the caller's pinned reusable commit, not the caller's tree, but a PR that edits the caller workflow can repoint or stub it, so the binding is enforced outside the workflow (the tracker's close and a required check). Caller snippet, inputs, PR template and spec: [`docs/ac-evidence/README.md`](docs/ac-evidence/README.md). |
| `actionlint.yml` | GitHub Actions workflow correctness lint via `arbitre --profile correctness` (non-gating). |
| `pr-metadata.yml` | Opt-in [packed PR metadata checks](docs/pr-metadata.md) with read-only permissions. |
| `dependency-review.yml` | PR dependency review; fails on newly introduced high-severity vulns. |
| `docker-security.yml` | hadolint (Dockerfile lint) + Trivy fs scan (vuln/misconfig/secret), both SARIF, non-gating. |
| `secret-scan.yml` | Single-job secret scan (`Betterleaks` PR-diff credential scan including merge patches and commit messages, and `TruffleHog` full-history scan with live verification and `--fail-on-scan-errors`, sharing one full-depth checkout). Both binaries are pinned by SHA-256; on pull requests `Betterleaks` reads `config_path` (default `.betterleaks.toml`) and `.betterleaksignore` from the base commit only (using an empty trusted ignore file when absent on base) and syntax-checks the head TOML copy with `betterleaks config check`, so a PR cannot loosen its own scan. |
| `privacy-sweep.yml` | Pull request check scanning added lines from the pinned hub commit (with base-commit repo rules) for identifiers, email addresses, public IPv4 addresses and credential shapes. Rules and local use: [`docs/privacy-sweep/README.md`](docs/privacy-sweep/README.md). |
| `scorecard.yml` | OpenSSF Scorecard supply-chain analysis (SARIF → Security tab) + publishes to the OpenSSF API for the [scorecard.dev](https://scorecard.dev) badge. No PAT needed — the fleet uses Repository Rulesets, readable with the default token. |
| `auto-rc.yml` | Cuts an automatic `vX.Y.Z-rc.N` prerelease off `main` once the aggregate CI check is green, versioned from the pending release-please version. Outputs `tag`; the caller feeds it into its own `publish.yml` and `binaries.yml`. |
| `arm-automerge.yml` | Applying the `release: ready` label to a release PR arms GitHub auto-merge, so it merges itself when checks pass instead of sitting red unnoticed. Opt in with `dispatch-release-please: true` (plus `actions: write`, a `workflow_run` trigger on the caller's CI workflow, and `workflow_dispatch: {}` on `release-please.yml`) so `GITHUB_TOKEN` merges dispatch `release-please.yml` automatically on both immediate and post-CI merges. |
| `ghcr-cleanup.yml` | Multi-arch-safe GHCR retention: keeps every stable release, the newest 10 RCs, and 7 days of edge images and dev charts. Matches each `charts/<name>` chart to `<name>` first, falling back to an unambiguous basename match (or the sole listed image when one chart and one image differ in name), and runs conflicting chart groups in isolated matrix batches while unmatched images keep independent per-package `keep-n-rc` and `edge-older-than` rules. Dry-run by default. |
| `changes.yml` | Classifies pull request diffs (`hub_pins_only`, `release_only`, `vended_only`, `docs_only`) so callers can skip unaffected application suites without dropping required checks, and optionally checks `tested_tree` on pushes. Caller pattern and spec: [`docs/changes/README.md`](docs/changes/README.md). |
| `red-proof.yml` | Runs a focused test on a pushed `ref` with read-only checkout. Pass `runtime: go`, a relative `package` and a `run_pattern` for `-run`, or `runtime: pytest`, a test path in `package` and a `-k` expression. Python uses the locked uv project and the `dev` group unless `python-group` names another. Use `pytest-no-cov: true` for projects with a suite coverage threshold. Use `runs-on` to choose a Linux runner. |
| `just-check.yml` | Checks out the caller, installs a pinned `just`, and runs one recipe (default `check`). For repos whose whole gate is one recipe on one runner; anything needing a matrix or toolchain caching should use the `setup-just` composite action inside its own job instead. |
| `helm-validate.yml` | Lints a Helm chart, renders configured value permutations and fixture files, and schema-validates the manifests with kubeconform against target Kubernetes versions. |
| `fleet-release-sweep.yml` | Not reusable — runs here daily and reports every public repo's release PR state into the `Release train status` issue. |
| `container-publish.yml` | Builds native OCI archives, blocks on HIGH/CRITICAL Trivy findings before any GHCR write, copies the exact scanned digests, then merges, signs, attests, generates SBOMs, and optionally publishes Helm. `trivy-ignore-file` points to a caller-owned reviewed exception file. `trivy-ignore-unfixed` defaults to `false`; opt in with `true` to ignore only vulnerabilities without a fix available for the scanned distribution. Filtered findings are also omitted from SARIF. Release candidates and edge builds scan linux/amd64 only and gate on fixable findings; `trivy-scan-all-platforms: true` (default `false`) runs that scan, its SARIF upload and gate on every platform. The first build of each UTC day reruns every `RUN` step instead of replaying it from the registry cache, so OS package fixes arrive within a day; later builds that day use the cache. The `org.opencontainers.image.revision` label is the checked-out commit, read back from each platform's built image before any push. `image-licenses` sets the licences label: empty keeps the licence the repository API reports at run time, an SPDX expression sets it, and `dockerfile` leaves the checked-out Dockerfile's own `LABEL` in place. |
| `binaries.yml` | Builds and attaches cross-compiled release binaries, checksums, archive SBOMs and optional cosign signatures to a GitHub Release via GoReleaser (companion to `container-publish.yml`). |
| `finalise-release.yml` | Publishes a completed release draft once all required publishers succeed, appending the sorted asset and registry-artefact inventory to the release notes. |

### Example caller

```yaml
name: CodeQL
on:
  push: { branches: [main] }
  pull_request: { branches: [main] }
  schedule: [{ cron: '16 2 * * 6' }]
permissions: {}
jobs:
  codeql:
    permissions:
      security-events: write
      packages: read
      actions: read
      contents: read
    uses: rknightion/.github/.github/workflows/codeql.yml@<release-sha> # vX.Y.Z
    with:
      languages: '[{"language":"python","build-mode":"none"},{"language":"actions","build-mode":"none"}]'
```

### Example caller — Scorecard

```yaml
name: Scorecard
on:
  push: { branches: [main] }
  schedule: [{ cron: '28 6 * * 4' }]
permissions: {}
jobs:
  scorecard:
    permissions:
      security-events: write
      id-token: write
    uses: rknightion/.github/.github/workflows/scorecard.yml@<release-sha> # vX.Y.Z
```

### Example caller — just check

```yaml
  gate:
    permissions:
      contents: read
    uses: rknightion/.github/.github/workflows/just-check.yml@<sha> # v1.x.y
    with:
      setup: true
```

Add the badge to the repo README:

```markdown
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/rknightion/<repo>/badge)](https://scorecard.dev/viewer/?uri=github.com/rknightion/<repo>)
```

## Composite actions (`.github/actions/`)

| Action | Purpose |
|---|---|
| `setup-go` | Install Go with a build cache per job, saved once a day from the default branch by the one job that sets `save: 'true'` (the test job). Takes `scope`, adds `-count=1` to `GOFLAGS`, and adds `-mod=readonly` when the job set no `GOFLAGS` and there is no vendor directory. A job that sets `GOFLAGS` keeps its own value, so a justfile default for `GOFLAGS` does not apply after this step. Not for release jobs. |
| `setup-just` | Install a pinned `just`. Use inside your own job when `just-check.yml` is too rigid (matrices, toolchain caching, extra steps). |
| `test-timings` | Put the ten slowest tests (and Go packages), possible flakes, skipped tests and missing reports in the job summary and write a JSON results file without test output or parameter values (`results-path` output, optional `results-path` and `shard` inputs), from `go test -json` or JUnit XML (pytest `--junit-xml`, vitest `--reporter=junit`, `bun test --reporter=junit`). Never fails the job. Pass `paths` and run it with `if: ${{ !cancelled() }}`; write Go reports with `gotestsum --jsonfile` or `go test -json`. |
| `setup-uv` | Install pinned uv with a lockfile-keyed cache. See the [shared Python standard](docs/python-standard.md) for opt-in vending and the consumer gate. |
| `broker-token` | Mint a short-lived, permission-scoped GitHub App installation token from the OpenBao broker. |
| `bao-secret` | Read a KV v2 secret from OpenBao into masked env vars. |
| `bao-grafana` | Lease a short-lived Grafana token from OpenBao into a masked env var, for one job. |
| `bao-cloudflare` | Lease short-lived Cloudflare credentials from OpenBao into masked env vars, for one job. |
| `bao-revoke` | Revoke the OpenBao session of `bao-grafana` or `bao-cloudflare`, which deletes its leased credentials. |
| `next-rc-tag` | Compute the next `vX.Y.Z-rc.N` tag for a pending release-please version. |
| `docs-check` | Check `docs/` in a pull request: page kinds, links and headings, and optionally that settings pages match the code. See [docs-check](docs/docs-check/README.md). |

### OpenBao secret reader

The `bao-secret` resolver logs a generic routing result. It masks the bare hostname of a plain
`https://host` address, and the address it resolves, before it writes `BAO_RESOLVE` to the job
environment. `broker-token`, `bao-cloudflare` and `bao-grafana` do the same.

Those masks come too late for the inputs. The GitHub runner can show action inputs and environment
values before the action's shell starts, defaults included, so mask private values in the
caller before invoking the action. This includes `bao-addr` and `resolve-via`. Also mask private
`role`, `mount`, `path` or Tailscale identity inputs. Use GitHub secrets for private inputs. For derived values, register
masks in an earlier trusted step using the environment keys that hold them. Mask the values, not
the key names, without echoing them as ordinary log output or enabling shell tracing. If a caller
cannot mask a private route value before invocation, it should not use that route in a job with
visible logs.

`assert-denial` is off by default. An opted-in caller must reserve `_bao-denial-fixture` in the
same KV v2 directory as its normal read for synthetic data only. The action checks one refusal,
then requires the normal read to succeed with the same session. The trusted endpoint must
forward authentication on both routes. The session is never a caller output.

### Grafana token for one job

`bao-grafana` leases a token from an OpenBao
[Grafana secrets engine](https://github.com/rknightion/openbao-plugin-secrets-grafana). The token
is deleted when the OpenBao session ends, so the login role needs `token_num_uses=0` and a
`token_ttl` at least as long as the job. Always finish with `bao-revoke`:

```yaml
      - uses: rknightion/.github/.github/actions/bao-grafana@<release-sha> # vX.Y.Z
        with:
          role: grafana-example
          grafana-role: ci-example
          bao-addr: ${{ secrets.BAO_ADDR }}
          tailscale-client-id: ${{ secrets.TS_WIF_CLIENT_ID }}
          tailscale-audience: ${{ secrets.TS_WIF_AUDIENCE }}
      - run: gcx resources push -p dashboards # reads GRAFANA_TOKEN
      - if: always()
        uses: rknightion/.github/.github/actions/bao-revoke@<release-sha> # vX.Y.Z
        with:
          token-file: ${{ runner.temp }}/bao-grafana-token
```

For a role that issues access policy tokens, `telemetry: "true"` also exports `GRAFANA_OTLP_ENDPOINT`,
`GRAFANA_OTLP_HEADERS`, `GRAFANA_OTLP_USER` and `GRAFANA_LOKI_USER`, all masked. Map the first two to
`OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_EXPORTER_OTLP_HEADERS` only on the step that sends telemetry.

## CodeQL policy

The reusable embeds the `security-extended` query suite, experimental-query exclusion, and common
path exclusions. Keeping the policy inside the workflow means the caller's pinned SHA owns both the
workflow logic and the query policy; no mutable `@main` configuration is fetched at runtime.
