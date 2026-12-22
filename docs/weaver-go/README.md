# Shared Go OpenTelemetry Weaver template

This directory holds a digest-pinned OpenTelemetry Weaver starter template for Go services and
exporters. It generates typed Go attribute, metric and span constants into
`internal/telemetry/semconv` alongside a Markdown reference in `docs/telemetry.md`, and fails CI
whenever the committed output drifts from the registry.

## Directory layout to copy

Copy `template/telemetry/` and `template/semconv.just` into the root of your Go repository:

```text
semconv.just
telemetry/
  registry/
    manifest.yaml
    attributes.yaml
    metrics.yaml
    spans.yaml
  templates/
    registry/
      go/
        weaver.yaml
        attributes.go.j2
        metrics.go.j2
        spans.go.j2
      markdown/
        weaver.yaml
        telemetry.md.j2
```

Add `import 'semconv.just'` to the repository's root `justfile` (or paste the recipes into it),
then rename the starter `myapp` namespace to your service namespace in:

- `telemetry/registry/manifest.yaml` (`name`, `description`, `schema_url`)
- `telemetry/registry/attributes.yaml`, `metrics.yaml` and `spans.yaml`
- `params` at the top of `telemetry/templates/registry/go/weaver.yaml` (`namespace`, `package`)
- `params` at the top of `telemetry/templates/registry/markdown/weaver.yaml` (`namespace`,
  `service_name`)

Author only concepts missing from standard OpenTelemetry conventions. Reference upstream attributes
(such as `http.request.method`, `server.address`, `http.response.status_code` and `error.type`)
through the pinned `dependencies` entry in `manifest.yaml` instead of duplicating them under your
service namespace.

## Shared exporter names

The registry in [`telemetry/registry`](../../telemetry/registry) defines the names every exporter uses to
report on itself, under `io.m7kni.exporter`. To generate constants for them, add it as a second dependency
in `telemetry/registry/manifest.yaml`, replacing `vX.Y.Z` with a release of this repository that has the
`telemetry/registry` directory:

```yaml
dependencies:
  - schema_url: https://opentelemetry.io/schemas/1.43.0
    registry_path: https://github.com/open-telemetry/semantic-conventions/archive/refs/tags/v1.43.0.zip[model]
  - schema_url: https://github.com/rknightion/.github/telemetry/0.1.0
    registry_path: https://github.com/rknightion/.github.git@vX.Y.Z[telemetry/registry]
```

Then list what the exporter emits in `telemetry/registry/shared.yaml`. Weaver leaves out a dependency's
definitions unless they are referenced or imported:

```yaml
imports:
  metrics:
    - io.m7kni.exporter.collector.last_success.timestamp
    - io.m7kni.exporter.collector.duration
    - io.m7kni.exporter.collector.errors
    - otel.sdk.exporter.operation.duration
  attribute_groups:
    - registry.io.m7kni.exporter
```

`just semconv` then writes `IoM7kniExporterCollectorDurationName` and the rest beside the service's own
constants. A copy of the template made before this section existed needs the attribute group filter from
`weaver.yaml` for both targets, or `IoM7kniExporterCollectorNameKey` is missing.

Two traps, both seen with Weaver v0.30.0:

- Use the `.git@<ref>[path]` form shown, not the `archive/...zip` form. With the zip of this repository
  Weaver finds no manifest, warns and exits 0 without the shared names.
- An import that matches nothing is also only a warning. `just semconv-check` catches it once the
  generated constants are committed, because they disappear from the fresh output. Check that the
  constants are there the first time.

To let Renovate move the pin, add this to `customManagers`:

```json
{
  "customType": "regex",
  "description": "Track the shared exporter registry in rknightion/.github.",
  "managerFilePatterns": ["/^telemetry/registry/manifest\\.yaml$/"],
  "matchStrings": ["https://github\\.com/(?<depName>rknightion/\\.github)\\.git@(?<currentValue>v[^\\[]+)\\["],
  "datasourceTemplate": "github-tags"
}
```

## Digest-pinned Weaver image and Renovate

`template/semconv.just` pins the `otel/weaver` container image by version tag and SHA-256 digest,
with a Renovate regex annotation immediately above it:

```just
# renovate: datasource=docker depName=otel/weaver
weaver_version := "v0.29.0@sha256:b54cbea7eab65797a68523244dfe91b075dcdca5da08138725c4380450b1f9ee"
```

Renovate has no built-in `just` manager, so the annotation alone will not update the pin. Add this
`customManagers` entry to the consumer repository's `renovate.json` so Renovate updates the tag
and SHA-256 digest together:

```json
{
  "customManagers": [
    {
      "customType": "regex",
      "description": "Track digest-pinned tool and container versions in justfile and semconv.just.",
      "managerFilePatterns": ["/^(?:justfile|semconv\\.just)$/"],
      "matchStrings": [
        "# renovate: datasource=(?<datasource>[^\\s]+) depName=(?<depName>[^\\s]+)\\s*\\n[a-z_]+_version := \"(?<currentValue>[^\"@]+)(?:@(?<currentDigest>sha256:[a-f0-9]+))?\""
      ]
    }
  ]
}
```

Keep the digest pin intact so local runs and CI always execute the exact same Weaver binary; do not
switch to a floating tag.

## Core Weaver commands

### Validate the registry (`weaver registry check`)

`weaver registry check -r registry` parses `telemetry/registry/`, resolves references against the
pinned upstream semantic conventions (`https://opentelemetry.io/schemas/1.43.0`, archive
`v1.43.0.zip[model]`) and runs schema and policy checks. Any unknown attribute reference, malformed
definition or schema error fails the command with a non-zero exit code.

### Generate Go constants and docs (`weaver registry generate`)

`just semconv` runs `weaver registry check`, invokes `weaver registry generate` for both the `go`
and `markdown` targets, and formats the generated Go package with `gofmt`:

- `internal/telemetry/semconv/attributes.go` - `attribute.Key` constants and typed enum `KeyValue`
  values for the service's own attribute groups (upstream dependency attributes are excluded).
- `internal/telemetry/semconv/metrics.go` - metric name, unit and description constants.
- `internal/telemetry/semconv/spans.go` - internal span name constants.
- `docs/telemetry.md` - generated Markdown reference for metrics, spans and attributes.

Commit both `internal/telemetry/semconv/` and `docs/telemetry.md` after running `just semconv`.

### Check for drift in CI (`just semconv-check`)

`just semconv-check </dev/null` validates the registry, generates Go and Markdown output into an
isolated temporary directory under `.tools/`, formats the Go output with `gofmt`, diffs both
`internal/telemetry/semconv` and `docs/telemetry.md` against the generated tree, and removes the
temporary directory on exit. Any missing file, registry error or drift exits non-zero and prints
the diff.

Use `template/ci-semconv.yml` to wire this into GitHub Actions, or add
`just semconv-check </dev/null` to your existing Go CI job after `setup-go` and `setup-just`.
GitHub-hosted `ubuntu-latest` and `ubuntu-26.04` runners already ship Docker.

## Optional live telemetry check (`weaver registry live-check`)

During local development or integration tests you can validate live OTLP telemetry emitted by the
service against `telemetry/registry` using `weaver registry live-check`:

```bash
just semconv-live-check 30
```

The recipe runs `otel/weaver` with:

- `--input-source otlp` and `--otlp-grpc-address 0.0.0.0` inside the container so Docker port
  forwarding reaches the listeners.
- Loopback-only host bindings (`127.0.0.1:4317` for OTLP/gRPC, `127.0.0.1:4318` for OTLP/HTTP
  and `127.0.0.1:4320` for the HTTP admin port with `/health`, `/stop`, `/report` and `/shutdown`).
- `--inactivity-timeout <seconds>` so the listener exits automatically once traffic stops (or send
  `POST http://127.0.0.1:4320/stop`).

Point the Go service's OTLP exporter at `http://127.0.0.1:4318` (HTTP/protobuf) or
`127.0.0.1:4317` (gRPC) while the listener is running. By default Weaver runs with
`--fail-on violation`: it exits `0` when no policy violations are observed and exits non-zero if
any violation is found. Pass `--fail-on improvement` for stricter local checks or `--format json`
when capturing reports in integration scripts.
