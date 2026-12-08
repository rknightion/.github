# Shared Python standard

Use uv to resolve, Ruff to lint and format, and ty to type-check. Keep the tools in the
project lockfile so the gate, editor and existing hooks agree.

## Adopt the base

Seed `.github/python/ruff.toml` with a byte-for-byte copy of the hub release's
[Ruff base](../vended/python/ruff.toml) in the adoption branch, or use the delivered copy if
already enrolled for Python. Once the consumer's adoption gate is green, set
`"python_standard": true` on its entry in the hub's [vending manifest](../vended/manifest.json).
The sync can take over the seeded copy without force. Pin the release commit when calling the
action. Do not edit the vended base in a consumer or add project-specific rules to it.

For a scripts-only project, this is a starting `pyproject.toml`. A packaged project keeps its
package metadata and build backend instead of setting `package = false`.

```toml
[project]
name = "example"
version = "0.1.0"
requires-python = ">=3.15"

[dependency-groups]
dev = ["ruff==0.17.6", "ty==1.0.0"]

[tool.uv]
package = false

[tool.ruff]
extend = ".github/python/ruff.toml"

[tool.ty.analysis]
respect-type-ignore-comments = false
```

Commit `uv.lock` from `uv lock`. A release-please version bump must update the lockfile in
the release pull request too. Set `.python-version` to `3.15` so uv selects that minor in CI
and locally. Python 3.15 is the floor for images, workflow runners and managed runtimes too.
Ruff infers its target from `requires-python`; do not carry a lower tool or syntax target.

## Run scripts with the right interpreter

- In a project, call utility scripts with `uv run --locked python <script>` in recipes, CI and
  docs. Use `sys.executable` for Python subprocesses and retain isolation flags such as `-I` and `-B`.
- A standalone utility run directly starts with `#!/usr/bin/env -S uv run --script` and a PEP 723
  script block naming `requires-python = ">=3.15"` and its dependencies.
- Git and agent hooks, plugin launchers, host services and cross-repository entry points must not
  let uv run code from an arbitrary working directory. A different repository can supply its own
  `.venv`. Use trusted Homebrew Python 3.15 instead. The agent estate's direct entry points use
  `#!/opt/homebrew/bin/python3`; a launcher can select and validate an absolute interpreter before
  executing it. A guard that cannot start its interpreter must fail, not skip.
- Record runtime exceptions and their reasons in `AGENTS.md`: Home Assistant integrations use its
  Python 3.14 runtime; OPNsense firewall textfile scripts use the firewall's FreeBSD Python; AWS Glue
  jobs use the Glue runtime; the fleet `rrsync-*` wrappers use their host's Python. Do not rewrite
  third-party vendored code to raise its floor.

The base adds the `PGH`, `TID251`, `I`, `UP`, `B`, `C4`, `SIM` and `RUF` rules to Ruff's defaults and uses 100 columns. Keep every
rule the project already passes: move a project's previous `select` to `extend-select`, not
a new `select` that replaces the base. For project-owned extensionless Python, list each script
or glob in Ruff's `extend-include` so check and format discover it. Pass those scripts to ty as
explicit paths alongside any other paths it should check; a `src.include` glob alone does not
make ty check them.

The vended `.github/privacy/sweep` is a standalone hub-owned program, not project Python.
Do not add it to Ruff discovery or to ty's explicit paths. If a broader Ruff include already
picks it up, add only that exact path to the consumer's `[tool.ruff]` `extend-exclude` list:
`extend-exclude = [".github/privacy/sweep"]`. This does not replace or disable any privacy check.

ty replaces mypy and runs as a gate. It has no shared `extend` setting. Fix the source instead
of rebuilding mypy's strict options or requiring annotations. Only relax noisy rules for tests,
using path-scoped `[[tool.ty.overrides]]`.

## Recipes and CI

`fmt` is the only mutating format recipe. `fmt-check`, `lint`, `typecheck` and `test` are the
checks, and `check` depends on all four. Keep other checks the repository already runs. For
example:

```just
fmt:
    uv run --locked ruff format .

fmt-check:
    uv run --locked ruff format --check .

lint:
    uv run --locked ruff check .

typecheck:
    uv run --locked ty check

test:
    uv run --locked python -m unittest discover -s tests

check: fmt-check lint typecheck test
```

CI runs the same `just check` after `uv sync --locked`, not a second copy of its commands.
After checkout and the pinned `setup-just` action, add these steps. Replace the placeholder
with the hub release commit and version.

```yaml
- uses: rknightion/.github/.github/actions/setup-uv@<release-sha> # vX.Y.Z
- run: uv sync --locked
- run: just check
```

`setup-uv` installs uv on `PATH`; it does not choose a Python version or sync the project.
Its optional `uv-version` input takes an exact `X.Y.Z` pin. Prefer its hub-owned default
(`0.13.12` at adoption). Keep exact `X.Y.Z` uv pins in CI (`setup-uv`) only; never set
`required-version = "==X.Y.Z"` in `[tool.uv]` inside `pyproject.toml`, because Homebrew patch
updates break local checks and git hooks. Omit `required-version` or use a minor range such as
`">=0.13.6,<0.14"`. The action delegates caching of uv downloads to upstream in automatic
mode, keyed by `uv.lock`, not by the virtual environment. GitHub-hosted PR and branch-push jobs
cache by default. Do not call it after checking out untrusted code in a privileged job.

If pre-commit is already installed, make its Ruff hooks call `uv run --locked ruff` with the
right subcommand rather than carrying another tool pin. Do not add pre-commit just for this.

## Turn guidance into checks

Put the reason for a repository rule in `AGENTS.md` and the repair in its lint message.
Use Ruff's banned API table for rules that can be expressed as an import or API name. For example:

```toml
[tool.ruff.lint.flake8-tidy-imports.banned-api]
"os.path.join".msg = "Use pathlib.Path and the / operator to join paths."
```

The base enables the check but does not ban any API for every project. A waiver names one
rule and gives a reason on the line, such as `# noqa: TID251 - The upstream shim needs a str.`
or `# ty: ignore[invalid-argument-type]  # The older stub omits the supported overload.`
Do not use blanket `--unsafe-fixes`. Do not narrow a catch only to satisfy `BLE001` or `S110`;
preserve the documented error behaviour and test the error path. A green lint result does not
prove correctness. See the [lint guidance](https://factory.com/news/using-linters-to-direct-agents)
and the [research preprint](https://arxiv.org/abs/2612.02421) (not peer reviewed).

## Structural rules with ast-grep

Use ast-grep for syntax or path boundaries that Ruff cannot express well. Install an exact
`ast-grep-cli` pin (`0.51.3` at adoption) through the project's tool setup. Run `ast-grep scan`
without fixes as part of `lint` when the project has rules, and `ast-grep test` as part of `test`.
Here is a minimal Python boundary rule. It catches direct `from app.handlers import …`
statements in the transport layer. The repair needs a design choice, so the rule gives a
message rather than an automatic rewrite. For a safe mechanical rewrite, add `fix` and verify
its output in the rule's test snapshot.

`sgconfig.yml`:

```yaml
ruleDirs:
  - rules
testConfigs:
  - testDir: rule-tests
```

`rules/transport-import.yml`:

```yaml
id: transport-import
language: Python
severity: error
message: Move the shared type to app.contracts and import it from there.
files:
  - src/app/transport/**/*.py
rule:
  pattern: from app.handlers import $$$NAMES
```

`rule-tests/transport-import-test.yml`:

```yaml
id: transport-import
valid:
  - from app.contracts import Event
invalid:
  - from app.handlers import Event
```

Generate the initial test snapshot with `ast-grep test --update-all`, review it, then commit it
with the rule and test. CI runs `ast-grep test` without updating snapshots. See the
[ast-grep rule test guide](https://ast-grep.github.io/guide/test-rule.html).
