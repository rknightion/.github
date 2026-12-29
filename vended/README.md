# Vended contributor kit

Files under `vended/` are copied into enrolled `rknightion`, `m7kni`, `BroTEK-Solutions` and `trustheader` repositories, so that any
person or coding agent can contribute from a clone alone. `scripts/vend/vend.py` does the copying
and `.github/workflows/vend-sync.yml` runs it on every push to `main` that changes `vended/` or
`scripts/vend/`, and by hand.

## What lands in an enrolled repository

| Source | Lands at | How |
| --- | --- | --- |
| `skills/<name>/` | `.agents/skills/<name>/` | Copied byte for byte, file modes included, except the few edits in `SKILL_REWRITES` (see Skills). |
| (none) | `.claude/skills/<name>` | A relative symlink to `../../.agents/skills/<name>`, because Claude Code reads only `.claude/skills/`. |
| `CONTRIBUTING.md` | `CONTRIBUTING.md` | The template, with the repository's own text kept between `<!-- vended:repo-facts:begin -->` and `<!-- vended:repo-facts:end -->`. |
| `AGENTS-block.md` | `AGENTS.md` | Only the text between `<!-- BEGIN vended: rknightion/.github -->` and `<!-- END vended: rknightion/.github -->` is managed. Without the markers the block goes after the first H1 and its first paragraph, or at the top when there is no H1. A missing `AGENTS.md` is created with the repository name as its H1. |
| `pull-request-block.md` | `.github/pull_request_template.md` | Only the text between the same `<!-- BEGIN vended: rknightion/.github -->` and `<!-- END vended: rknightion/.github -->` markers is managed: the `## Issue` and `## Acceptance evidence` sections, offering the one `Evidence:` line first and the table as the longer form. See Pull request template. |
| `docs-style.md` | `.github/docs-style.md` | Copied byte for byte and recorded with its SHA-256. The fleet documentation style guide; the vended `AGENTS.md` block points contributors and agents at it. On by default; opt out with `"docs_style": false`, which leaves the file in place and drops its record. |
| `privacy/sweep` | `.github/privacy/sweep` | Copied for local runs. CI runs the reusable `privacy-sweep.yml` instead. |
| `privacy/identifier-patterns.txt` | `.github/privacy/identifier-patterns.txt` | Copied beside the sweep, which reads it as its default patterns. |
| `grafana/Dockerfile` | `.grafana/Dockerfile` | Copied byte for byte, only where the manifest entry sets `"grafana_sandbox": true`. It is the Grafana Assistant sandbox image; the root `README.md` says how it is built. The rest of `.grafana/` belongs to the repository. |
| `grafana/prune/` | `scripts/grafana-prune-rules.py` and `scripts/test_grafana_prune_rules.py` | Copies the rule prune helper and its offline test when the manifest entry sets `"grafana_prune": true`. Existing copies at these paths are adopted only if they match the known originals or the shared copy. |
| `python/ruff.toml` | `.github/python/ruff.toml` | Copied byte for byte when the manifest entry sets `"python_standard": true`. Consumers extend it from their own Ruff configuration. See the [shared Python standard](../docs/python-standard.md). |
| `python/AGENTS-fragment.md` | Inside the managed `AGENTS.md` block | Appended only for `"python_standard": true` when `agents_block` is on. Otherwise the shared block is unchanged. |
| `DESIGN.md` | `DESIGN.md` | Copied byte for byte when the manifest entry sets `"design_md": true`. It is the generated summary of the Orbit design system, for repositories that use Orbit. See Orbit design summary. |
| `telemetry/names.md` | `.github/telemetry-names.md` | Copied byte for byte when the manifest entry sets `"telemetry_names": true`, which every exporter does. The words and names exporters share; `scripts/vend/test_vend.py` fails when its names differ from `telemetry/registry/`. |
| `telemetry/AGENTS-fragment.md` | Inside the managed `AGENTS.md` block | One line pointing at that page, only for `"telemetry_names": true` when `agents_block` is on. |
| `workflow-policy/` | `.github/workflow-policy/` | `collect.rb` and `self-test`, copied byte for byte when the manifest entry sets `"workflow_policy": true`. See Trusted workflow policy. |
| (none) | `.vended.json` | The record of what was vended: source, ref, commit and a SHA-256 for each managed file. |

The engine never writes `.github/privacy/patterns.txt`, `.github/privacy/allow.txt` or
`.github/privacy/exempt.txt`; those belong to the repository. Line endings of an existing `CONTRIBUTING.md` or `AGENTS.md` are kept.

Nothing under `.github/workflows/` is vended. The sync token has no `workflows` permission, and a
repository's callers of the reusable workflows here are written by hand when it migrates.

## Grafana rule pruning

The shared `grafana-prune-rules.py` came from graph2otel and tailscale2otel, where it was identical.
The offline test came from tailscale2otel. Both files are licensed under Apache-2.0; see
[`grafana/prune/LICENSE`](grafana/prune/LICENSE). Keep the consumer's workflow and arguments in
its own repository. The `grafana_prune` flag is independent of `grafana_sandbox`.

## Trusted workflow policy

The `Trusted workflow lint` check of a public repository. The repository keeps a copy of
[`docs/workflow-policy/workflow-policy.yml`](../docs/workflow-policy/workflow-policy.yml) as
`.github/workflows/workflow-policy.yml`, written by hand because the sync cannot write workflows.
That workflow reads `collect.rb` and `self-test` from the pull request's base commit, so a pull
request that changes them is judged by the copy already on the base branch. The base commit is the
first parent of the merge commit GitHub built for the run. The event's `base.sha` is not used: it
goes stale once the base branch moves.

The caller also runs on `edited`, because retargeting a pull request leaves its head, and so the old
result, in place. It fails when the base commit is not on the pull request's base branch; push or run
`gh pr update-branch` then. The other callers here leave `edited` out, as this one has no
concurrency group to cancel a run with.

Everything the check approves is in the repository's own `.github/workflow-policy/policy.json`,
which the sync never writes and the engine reads from the base. The check refuses a repository
without it. Both keys are required:

```json
{
  "audited_workflows": {
    "ac-evidence.yml": ["<git blob id of an audited version>"],
    "pr-metadata.yml": ["<git blob id of an audited version>"]
  },
  "runners": {
    ".github/workflows/ci.yml": {
      "native-checks": "ubuntu-24.04-arm",
      "linux": {"matrix": {"include": [{"runner": "ubuntu-24.04"}, {"runner": "ubuntu-24.04-arm"}]}}
    }
  }
}
```

`audited_workflows` holds the versions of the shared reusable workflows this repository has
audited, by the blob id `git rev-parse <commit>:.github/workflows/<name>` prints. The list is per
repository on purpose: a vend pull request merges by itself, so it must not be able to approve a
new version of a hub workflow.

A job that needs an image other than `ubuntu-24.04` is named in `runners` and must match exactly (a
matrix job also runs on `${{ matrix.runner }}`), and its workflow is checked whatever its triggers
are. Only images in `HOSTED_IMAGES` in `collect.rb` can be named. This includes `ubuntu-26.04`
and `ubuntu-26.04-arm`.

A new version or exception therefore merges before the pin bump or job that uses it.

To enrol: land `policy.json`, set the manifest flag and let the sync pull request merge, then
replace the workflow in its own pull request.

## Orbit design summary

Design tools and agents look for a `DESIGN.md` at the repository root. `vended/DESIGN.md` is a copy of
<https://design.m7kni.io/DESIGN.md>, which the design system generates and publishes. Never edit it here or
in a consumer. The daily `design-md-resync` workflow opens a pull request when the published file
changes; merging it sends the new copy to every opted-in repository. To avoid the wait, start that workflow
by hand, or run `just design-md-resync` and open the pull request yourself.

A root `DESIGN.md` that was not vended and differs from the copy is refused (except the one hand-copied
version in `ADOPTABLE` in `scripts/vend/vend.py`, which is replaced), so a repository with its own
design document should not opt in. Opting out removes the file when it still matches the record.

## Pull request template

Many enrolled repositories carry a template whose Issue and Acceptance evidence sections offer only the long table, so agents open pull requests the evidence check then fails. The block fixes those two sections and leaves the rest of the repository's template (checklists, "Verified" wording) alone.

- **Where.** GitHub reads a single template from `.github/`, the repository root or `docs/`, matching the file name without regard to letter case. The sync manages the file already there, trying `.github/`, then the root, then `docs/`, and creates `.github/pull_request_template.md` only when none exists. A `PULL_REQUEST_TEMPLATE/` directory of several templates is the repository's own and is never touched; a repository with only that gets a default template beside it. A `.txt` template is not recognised.
- **First sync, no markers.** A template that ends in a `## Issue` section followed only by a `## Acceptance evidence` section, holding nothing but comments and the table, has that tail replaced by the block. Any other shape (prose in those sections, other sections after them) gets the block appended at the end and nothing else changes. No text is ever deleted beyond that legacy tail.
- **No template.** The new file is the hub's full template, `docs/ac-evidence/pull_request_template.md`, with the block in it. That file holds the block verbatim between the markers, and `scripts/vend/test_pr_template.py` fails when it and `pull-request-block.md` differ. Edit the block in `vended/pull-request-block.md`, paste it between the markers in the docs template, and the test says whether they match.
- **Later syncs.** The record holds the hash of the managed block only, at the path the file has. A block edited since the last sync is refused without `--force`, like the `AGENTS.md` block; text outside the markers is the repository's and is never compared. Deleting the file or the block is not an opt-out.
- **Opt out** with `"pr_template": false`. The file is then left in place and its record is dropped.
- **Nothing in the block counts as evidence on its own.** Every `Evidence:`, `Refs`, `Task: none` and closing-keyword mention is inside an HTML comment, and `scripts/ac-evidence/ac-evidence-check.test.mjs` runs the block through the checker's parse functions to prove it.

## Skills

There are two kinds of skill under `skills/`:

- **Pinned upstream skills** are copied unchanged from an upstream repository at the commit
  recorded in `upstream.lock.json`, with that repository's `LICENSE` beside them. A skill that carries
  its own `LICENSE` upstream keeps it, and the repository's goes beside it as `LICENSE.root`. Today they all
  come from [dzhng/skills](https://github.com/dzhng/skills). Never edit one: change the pin with
  `just vend-resync <sha>` (which runs `scripts/vend/resync.py` and then the checker) and review the
  upstream diff in the pull request. If an upstream skill moves, update its path in the lock
  before resyncing. `SKILL_REWRITES` in `scripts/vend/vend.py` adjusts links for the consumer's flat
  skill layout, drops links to skills it does not receive and aligns the test workflow with
  the repository's proof rules. Each edit must match its source exactly once. Upstream drift
  fails both `check-vended` and sync. The lock also pins upstream skills marked `"vend": false`,
  those are not vended to repositories, but the owner's agent homes install the same pin.
- **Our own skills** carry a `Source:` line, a "Changes from the source" note and a `LICENSE`
  matching their frontmatter `license:`. `repo-conventions` holds everything the pinned skills get
  wrong for these repositories, and the vended `AGENTS.md` block says it overrides them.
- **Adapted skills** are ours, started from an upstream skill. The `adapted` key of
  `upstream.lock.json` records the upstream commit each was last compared with, and
  `upstream-base/<name>/` keeps upstream's files at that commit. Never edit those.
  `just vend-upstream` (also run by CI) lists newer upstream commits and never fails. To take them,
  run `just vend-resync <sha> --source <owner/repo>`: it merges upstream's change into our copy. On a
  conflict it writes nothing and shows the hunks; edit our copy by hand, then run it again with
  `--resolved <name>`. Only the files listed in the lock are merged, so check the listed commits for
  other files.

Every directory under `skills/` is in the default set unless its `SKILL.md` frontmatter says

```yaml
metadata:
  vended: opt-in
```

`postgres-query-and-schema` is opt-in: a repository gets it only when its manifest entry lists it
in `skills`. No skill in the default set may cite or link an opt-in skill.

`just check-vended` runs `scripts/vend/check_skills.py`:

- A pinned skill must match the lock byte for byte, file modes included, plus the source's
  `LICENSE` (`LICENSE.root` when the skill has its own). It skips the provenance, licence-frontmatter and name-mention rules.
- Our own skills need frontmatter, a licence of MIT or Apache-2.0 whose text is in `LICENSE`, the
  `Source:` line and the "Changes" note, and may not name a skill that is not vended.
- Every skill: no `allowed-tools`, no symlink, UTF-8 only, no banned term, and each inline or
  reference-style link to another skill, read as a consumer receives it, must reach a vended skill.
  The publisher rewrites `audit-tests` links to `pre-pr-review`; the pinned source is unchanged.
- The contributor guide, shared block and optional Python fragment are checked for repeated maintainer
  instructions. The check flags known blanket failure-first wording in these files and the testing
  skills as published. Sync reports matching paragraphs or proof exceptions in a consumer's
  `AGENTS.md` and `LOOP.md` as notes with line numbers only. Maintainers decide which local rules
  are intentional. The publisher leaves local text intact.
- Dead references, in every skill and in the two contributor files: a relative markdown link must
  resolve to a file a consumer has (a link into another skill is left to the rule above), and
  `CONTRIBUTING.md` and the `AGENTS.md` block may not name `release-please-config.json`, which many
  consumers lack, by its bare root name in prose or inline code. Relative links include
  `[text](<path with spaces>)` and `[label]: path` definitions. Links inside code and any name inside
  a fenced block are examples and are not checked. The sync runs the
  same check against the repository it is syncing and refuses, writing nothing, when vended text
  links a file it will not have (a directory whose vended files are all being removed counts as gone); there the conditional file counts as present when the repository
  has it. A repository that takes only some skills (`skills` in its entry) is therefore refused when
  a chosen skill links one it left out.
- `CONTRIBUTING.md` and `AGENTS-block.md` are read by people, so they also may not use an em dash,
  en dash or double hyphen. Skills are read only by agents and are exempt.

The banned terms in `check_skills.py` are generic. To also check names that must not be spelled out
in this public repository, list them one per line in a private file (`#` starts a comment line) and
point `VENDED_EXTRA_TERMS_FILE` at it when running `just check-vended`. A set variable naming a file
that cannot be read is a usage error (exit 2).

## Enrolling a repository

Set up the consumer's checks before enrolling it. Use the table above to identify what the sync
will write. After the first sync, `.vended.json` lists the managed files; it does not list itself
or the `.claude/skills/` symlinks.

- **Formatters and format checks:** exclude vended files, the skill symlinks and managed regions
  in shared documents. If a formatter cannot skip just a managed region, exclude the containing
  file. Reformatting managed content makes the next sync refuse it as a local edit.
- **Hygiene scans:** exclude only managed paths or regions that would trigger repo-specific
  false positives. For example, exempt the vended privacy sweep files from a rule that flags
  literal private address ranges: those files list ranges to detect, not addresses in use.
  Keep scanning local files and the consumer's own text.
- **File lists and checksum manifests:** leave vended files, the skill symlinks and `.vended.json`
  out of release manifests that do not ship or verify the contributor kit. Leave out shared
  documents if the checksum covers the whole file; the sync can change their managed regions.

1. Grant OpenBao permission set access first: add the repository to the `repositories` list of
   the OpenBao permission set for its owner (`vend-sync-<owner>`, lowercased: `vend-sync-rknightion`,
   `vend-sync-m7kni`, `vend-sync-brotek-solutions` or `vend-sync-trustheader`). Without this grant,
   the brokered token cannot reach the repository and receives HTTP 403 or 404.
2. Add an entry to `vended/manifest.json` and merge the pull request:

   ```json
   {"repo": "rknightion/example", "contributing": true, "agents_block": true, "privacy_sweep": true, "pr_template": true}
   ```

   Leave out `skills` to get the default set, or list skill names to choose them. A flag left out
   counts as true (this includes `docs_style`), except `grafana_sandbox`, `grafana_prune`, `python_standard`, `design_md`, `telemetry_names` and `workflow_policy`, which count as false. Opt in to
   any of them with `true`. Do not opt in for Python before the [consumer gate](../docs/python-standard.md)
   is green.

   Merging `vended/manifest.json` immediately triggers `.github/workflows/vend-sync.yml` on `push`
   to `main`, which fails with HTTP 403 or 404 if the repository is not already in the OpenBao
   permission set from step 1.
3. Wait for that `push` run of `vend-sync` to sync the repository, or run `vend-sync` by hand
   (`workflow_dispatch`) giving the repository as `repo` if you need to re-run it alone.
   It opens one pull request from the branch `vend/rknightion-github` and turns on auto-merge
   when the repository allows it. If auto-merge is disabled, the sync succeeds with a warning
   and leaves the pull request open for a maintainer to merge.

For automatic merging, the repository must allow auto-merge and have a ruleset with at least one required status check
(every repository migrated to the tracker has both). Without a required check GitHub refuses to arm
auto-merge on an already mergeable pull request ("clean status"), the sync reports that repository
as failed, and the pull request waits for a maintainer to merge it.

When `.vended.json` has no `CONTRIBUTING.md` entry, the sync takes over an existing
`CONTRIBUTING.md` only when it has the repo-facts markers and everything outside the region is an
exact copy of the template. That is how a migration adopts the file: copy the template and write
the repository's facts between the markers. A file without the markers, or whose text outside the
region differs from the template, is refused rather than replaced. Fix it and run the sync again,
or run `vend.py apply --force` locally and review the diff; `--force` keeps the region and replaces
the rest.

## Local edits are protected

`.vended.json` records the hash of every file the engine manages. For `CONTRIBUTING.md` the hash
covers everything outside the repo-facts region, and for `AGENTS.md` and the pull request template only the managed block. When
a managed file in the target still exists but no longer matches its recorded hash, the sync
refuses, names the file and writes nothing, so an edit to a managed file is never overwritten
without `--force`. `vend-sync` deliberately refuses local edits on `workflow_dispatch` as well as
`push`, and offers no `force` workflow input. To recover from drift, fix or revert the drift in
the target repository, upstream the fix here, or run `scripts/vend/vend.py apply --force` locally
when the local change should be thrown away. A skill dropped from a repository's set is removed
only when its files still match the record.

Deleting is not an edit and not an opt-out. A deleted managed file is written again by the next
sync, an `AGENTS.md` whose block (markers included) was removed gets the block inserted again, and
a deleted `AGENTS.md` is recreated. To stop receiving a file, opt out in the repository's entry in
`manifest.json` here: set the relevant flag to `false`, or list only the wanted skills in `skills`.
The next sync leaves `CONTRIBUTING.md`, `AGENTS.md`, `.github/docs-style.md` and the pull request template in place for the
repository to own. It removes a dropped skill, the privacy files, the Grafana Dockerfile, the Grafana prune helper and its test, `DESIGN.md`, the telemetry names page, the
workflow policy engine or the Ruff base when they still match the record. Remove the project's `extend` setting before opting out
of the Ruff base. If `agents_block` remains on, opting out of `python_standard` also removes the
Python guidance from the managed block.

The record is trusted only for paths the engine can own: files under `.agents/skills/<name>/`,
`.github/privacy/sweep`, `.github/privacy/identifier-patterns.txt`, `.grafana/Dockerfile`,
`.github/python/ruff.toml`, `.github/docs-style.md`, `.github/telemetry-names.md`, `.github/workflow-policy/collect.rb`, `.github/workflow-policy/self-test`, `scripts/grafana-prune-rules.py`, `scripts/test_grafana_prune_rules.py`, `DESIGN.md`, `CONTRIBUTING.md`, `AGENTS.md` and a pull request template in `.github/`,
the root or `docs/`. A record naming any other path is a usage error (exit 2). `--force` then treats the
record as absent; it never deletes a path outside that set.

## Running it by hand

```bash
uv run --locked python scripts/vend/vend.py list
uv run --locked python scripts/vend/vend.py apply --target ../example --repo rknightion/example --dry-run
uv run --locked python scripts/vend/vend.py apply --target ../example --repo rknightion/example --ref v1.2.3
```

`apply` prints a JSON summary of changed paths and exits 0 when it changed something or nothing
needed changing, 1 when it refused (a local edit, a name clash, an unsafe path), and 2 on a usage
error. A run that refuses writes nothing at all.
