# Shared Go standard

Use `golangci-lint` v2 to lint and format Go code, `go test` to verify behaviour, and `just` as
the repository task surface so local checks and CI run the same gate. This hub does not pin a
fleet Go runtime; each repository chooses its Go version in `go.mod`.

## Adopt the base

Copy the canonical v2 configuration [`.golangci.yml`](go/.golangci.yml) to `.golangci.yml` at the
repository root. Keep `version: "2"` and the baseline sections intact, then add project-specific
rules or exclusions beside them.

The baseline enables:

- `linters.default: standard` (`errcheck`, `govet`, `ineffassign`, `staticcheck`, `unused`).
- Extra linters under `linters.enable`:
  - `bodyclose` - catches unclosed HTTP response bodies.
  - `errorlint` - enforces `errors.Is`, `errors.As` and `%w` error wrapping.
  - `gosec` - flags common security hazards (excluded on `*_test.go` files so fixtures stay clean).
  - `misspell` - catches common spelling mistakes without forcing a US-only locale.
  - `unconvert` - removes redundant type conversions.
- Formatters under `formatters.enable`:
  - `gofmt` - standard Go formatting.
  - `goimports` - canonical import grouping and unused-import cleanup.

In `golangci-lint` v2, `gofmt` and `goimports` belong under `formatters.enable`, not
`linters.enable`. `golangci-lint run` runs linters only; `golangci-lint fmt` and
`golangci-lint fmt --diff` run the configured formatters.

Validate configuration edits with:

```bash
golangci-lint config verify
```

## Recipes and CI

Pin an exact `golangci-lint` v2 release version in the repository so local runs and CI agree.
In `justfile`, keep `fmt` as the only mutating format recipe and make `check` depend on
`fmt-check`, `lint` and `test`. Keep any extra checks the repository already runs.

```just
set shell := ["bash", "-euo", "pipefail", "-c"]

# renovate: datasource=github-releases depName=golangci/golangci-lint
golangci_lint_version := "2.15.0"

tools := justfile_directory() / ".tools"
export PATH := tools + ":" + env('PATH')

# install pinned Go lint tooling into .tools/
setup:
    mkdir -p "{{ tools }}"
    GOBIN="{{ tools }}" go install github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v{{ golangci_lint_version }}

# format Go sources in place
[group('check')]
fmt:
    golangci-lint fmt

# verify Go formatting without modifying files
[group('check')]
fmt-check:
    golangci-lint fmt --diff

# lint Go sources with the repository .golangci.yml
[group('check')]
lint:
    golangci-lint run ./...

# run Go tests
[group('check')]
test:
    go test ./...

# full gate
[group('check')]
check: fmt-check lint test
```

`golangci-lint` maintainers prefer pre-built release binaries over `go install` when build speed
or Go toolchain skew matters. In GitHub Actions, either install the pinned release binary with
checksum verification, or run the SHA-pinned `golangci/golangci-lint-action` with an explicit
`version: v2.15.0` (matching the `justfile` pin) and `args: ./...`, alongside `just fmt-check`
and `just test`. Do not maintain a second copy of linter flags in CI.

## Turn guidance into checks

Put the reason for a repository rule in `AGENTS.md` and the repair in the linter message.
`docs/go/.golangci.yml` leaves `depguard` and `forbidigo` commented out because architectural
boundaries and banned calls depend on the project. Enable them in `.golangci.yml` when a rule
repeats in review.

### Architectural and package boundaries with `depguard`

Use `depguard` to block deprecated packages or enforce layer boundaries (for example, keeping
transport packages from importing internal storage packages). Add `depguard` to `linters.enable`
and add rules under `linters.settings.depguard`:

```yaml
version: "2"

linters:
  default: standard
  enable:
    - bodyclose
    - depguard
    - errorlint
    - gosec
    - misspell
    - unconvert
  settings:
    depguard:
      rules:
        deprecated-stdlib:
          list-mode: lax
          files:
            - $all
            - "!$test"
          deny:
            - pkg: io/ioutil
              desc: Use os or io instead of the deprecated io/ioutil package.
        transport-boundary:
          list-mode: lax
          files:
            - "**/internal/transport/**/*.go"
            - "!$test"
          deny:
            - pkg: github.com/example/app/internal/storage
              desc: Move shared contracts to internal/domain and inject an interface instead.

formatters:
  enable:
    - gofmt
    - goimports
```

### Banned calls with `forbidigo`

Use `forbidigo` when a package stays allowed overall but specific functions or methods must not
be called in production code. Set `analyze-types: true` so patterns resolve through Go's type
checker rather than raw text. Add `forbidigo` to `linters.enable` and configure
`linters.settings.forbidigo`:

```yaml
version: "2"

linters:
  default: standard
  enable:
    - bodyclose
    - errorlint
    - forbidigo
    - gosec
    - misspell
    - unconvert
  settings:
    forbidigo:
      analyze-types: true
      forbid:
        - pattern: ^fmt\.Print.*$
          msg: Use structured logging (log/slog) instead of fmt.Print*.
        - pattern: ^http\.DefaultClient$
          msg: Construct an *http.Client with explicit timeouts instead of http.DefaultClient.
  exclusions:
    rules:
      - path: _test\.go$
        linters:
          - forbidigo
          - gosec

formatters:
  enable:
    - gofmt
    - goimports
```

### Waivers

Keep waivers narrow and specific. Name the exact linter and explain why on the same line:

```go
resp, err := client.Do(req) //nolint:bodyclose // Caller closes resp.Body on return.
```

Never add a bare `//nolint` without a linter name and reason.

## Dead code with `deadcode`

`unused` inside `golangci-lint` checks unexported symbols within a package. For whole-program
reachability across packages, use `golang.org/x/tools/cmd/deadcode`, which builds a call graph
using Rapid Type Analysis (RTA).

Install a pinned version into `.tools/` or track it with a `go.mod` `tool` directive (Go 1.24+),
replacing `vX.Y.Z` with the pinned `golang.org/x/tools` release tag:

```bash
# Repo-local binary install
GOBIN="$PWD/.tools" go install golang.org/x/tools/cmd/deadcode@vX.Y.Z

# Or track in go.mod (Go 1.24+)
go get -tool golang.org/x/tools/cmd/deadcode@vX.Y.Z
```

Run it across the module including tests:

```bash
deadcode -test ./...
```

Understand two important caveats before deleting reported functions:

- **Main packages vs libraries.** Without `-test`, `deadcode` starts only from `main` packages; a
  library-only module has no `main` entry point. Passing `-test` adds test, benchmark and
  executable `Example...` functions as roots so library code exercised by tests is marked
  reachable. An `Example...` function without an `Output:` comment is not executed by `go test`
  and does not count as an entry point.
- **Exported library symbols.** `deadcode` only sees packages inside the current module. Exported
  functions or methods intended for external callers will be reported as unreachable if no local
  `main` package or test calls them. On public libraries, treat `deadcode -test ./...` as an
  audit signal for missing test coverage or genuinely retired code, not an automatic delete list.
