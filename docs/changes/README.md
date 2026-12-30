# changes: fast paths for pull requests that cannot affect the application

`.github/workflows/changes.yml` is a reusable workflow that classifies a pull request's changes, so a caller's CI
can skip its application suites (tests, image builds) on four kinds of pull request that cannot affect them:

- a Renovate pull request that only moves the SHA pins of this hub's reusable workflows (`hub_pins_only`),
- a release-please pull request (`release_only`),
- a vend-sync pull request (`vended_only`),
- a documentation-only Markdown pull request (`docs_only`).

Lint, security checks and `ci-success` always run. As an opt-in it also says when a push to the default branch carries
a tree its merged pull request already tested (`tested_tree`, see Tested tree on a push). The classifier is `scripts/changes/classify.py`, checked out
from this repository at the commit the caller pinned; its tests are `tests/test_changes_classifier.py`.

## Never a workflow-level paths filter

Do not put `paths` or `paths-ignore` on a workflow that reports a required check. A workflow that does not run
reports nothing, so the required check never arrives and the pull request cannot merge. The fast path is a job-level
`if:` behind a `changes` job, so every job still reports.

## Outputs

All are strings.

| Output | Value |
| --- | --- |
| `app` | `'true'` unless one of the four below is `'true'`. Gate application suites on this. |
| `hub_pins_only` | `'true'` when the pull request was opened by a `renovate-authors` login from a branch of the same repository, every changed file is a modified file under `.github/workflows/`, and every changed line replaces a job-level `uses: rknightion/.github/.github/workflows/<file>@<40-hex sha>` line in place, with the same indent, quoting and reusable file; only the SHA and the trailing comment may differ. A composite action pin (`.github/actions/...`), any other action, an added or removed line, or any other change makes it `'false'`. |
| `release_only` | `'true'` when the changed files are only changelogs, `.release-please-manifest.json` and `version-files` entries; the manifest keeps the same entries and changes only their version values; and in each version file only its designated versions change, each to a new version in the manifest (see Version files). A version file that changes without the manifest makes it `'false'`. A pull request that only adds or modifies the configured changelogs is `'true'`. |
| `vended_only` | `'true'` when every changed file (and the old name of a renamed one) matches a `vended-paths` glob. Always `'false'` without the input. |
| `docs_only` | `'true'` when every changed file (and the old name of a renamed one) is an ordinary non-hidden `.md` file at the repository root or under `docs/`, excluding `pull_request_template.md` templates and test-parsed contract docs (`docs/ac-evidence/README.md`, `docs/changes/README.md`). |
| `hub_workflows` | JSON list of the reusable workflow file names whose pins move, such as `["binaries.yml","zizmor.yml"]`, when `hub_pins_only`; otherwise `[]`. |
| `tested_tree` | `'true'` only on a push to the default branch whose tree its merged pull request already tested and passed every `tested-check` check on (see Tested tree on a push). `'false'` when `tested-check` is empty, on any other event and in any doubt. It never changes `app` or the other outputs: a push still gives `app` `'true'`. |
| `reason` | One line saying why, also written to the job summary alongside `tested_tree_reason` (which gives the exact reason for every `tested_tree` hit, miss or disabled state). With `tested-check` set, `reason` ends with `; tested_tree true: ...` or `; tested_tree false: ...`. |

## Inputs

| Input | Default | Meaning |
| --- | --- | --- |
| `runs-on` | `ubuntu-latest` | Runner label. The runner needs `python3` 3.10 or newer (3.11 or newer for TOML version files). A caller that cannot use hosted runners passes its self-hosted label. |
| `renovate-authors` | `rknightion-renovate[bot]` | Pull request author logins, comma or newline separated, whose pull requests can be `hub_pins_only`. |
| `version-files` | empty | One entry a line: the files release-please bumps besides the changelogs and manifest, each with the field or whole-file version it bumps. See Version files. |
| `changelog-paths` | `CHANGELOG.md` | One exact repository-relative path per line, not globs. If set, this replaces the default. Include `CHANGELOG.md` if both it and a non-root changelog should count. Adds and in-place edits count; renames and removals do not. |
| `vended-paths` | empty | Newline-separated globs of the files the vend-sync manifest owns in the repository. |
| `tested-check` | empty | Check run names, one a line, that the merged pull request must have passed on its head or recorded test merge for `tested_tree` to be `'true'`. Pass it on `pull_request` runs too so `classify` records the test merge commit. Empty turns `tested_tree` off: it is `'false'` and no extra API call is made. |

Globs: `**` spans directories, `*` and `?` stay inside one path segment, and a pattern matches the whole path from
the repository root. A blank line, or one starting with `#`, is ignored.

The files vend-sync writes (`vended/README.md`, "What lands in an enrolled repository"):

```yaml
      vended-paths: |
        .agents/skills/**
        .claude/skills/**
        CONTRIBUTING.md
        AGENTS.md
        .github/pull_request_template.md
        .github/privacy/sweep
        .github/privacy/identifier-patterns.txt
        .grafana/Dockerfile
        .vended.json
```

Leave out any of them that a gated job builds or tests, for example `.grafana/Dockerfile` where a gated job builds
that image.

## Version files

A changed manifest needs a complete in-place diff. The classifier also reads the manifest through the contents API
at the merge base and head. Both copies must map the same set of entries to version strings, with no duplicate keys.
If either copy cannot be read or validated, `release_only` is `'false'`.

Each `version-files` line is a glob, optionally followed by a field selector or `:whole`. Only the designated
versions may change, and only to a version from a changed manifest entry. Any other change in the file, including a
dependency moved to exactly the version being released, makes `release_only` `'false'`.

| Entry | File | What may change |
| --- | --- | --- |
| `README.md`, `version.go` | any non-JSON file | Only lines release-please's generic updater owns: a line carrying `x-release-please-version`, or a line between `x-release-please-start-version` and `x-release-please-end` with the start marker inside the same diff hunk. |
| `charts/app/Chart.yaml:$.version` | `.yaml` or `.yml` | Only the top-level `version: <version>` line (unindented, optionally quoted or commented). Repeat the glob for a second key, such as `:$.appVersion`. A nested path is not supported in YAML. |
| `package.json:$.version`, `package-lock.json:$.packages[""].version` | `.json` | The file is read through the contents API at the merge base and at the head. The head file must equal the merge-base file with only the named fields set, each a version string. Duplicate keys, a missing field or a read failure make it `'false'`. A bare JSON glob never passes. |
| `version.txt:whole` | plain version text | Both files contain only the version, with at most one trailing newline. The newline must stay the same. |
| `pyproject.toml:toml:project.version`, `uv.lock:toml:package.app.version` | TOML | Only the named single-line quoted version values may change. The file is parsed at both commits to check the keys, and no other text may change. For `uv.lock`, `package.<name>.version` selects the unique `[[package]]` with that name, whose source must be editable or virtual at `.`. |

JSON paths are `$` followed by `.key` or `["key"]` segments: objects only, no array indexes or wildcards. TOML selectors
use bare dotted keys, with no array indexes or wildcards. Repeat the glob to name another field of the same kind.
Do not combine a TOML selector or `:whole` with another entry kind for the same file. An unparseable entry fails closed.

```yaml
      version-files: |
        charts/app/Chart.yaml:$.version
        charts/app/Chart.yaml:$.appVersion
        charts/app/README.md
        package.json:$.version
```

## Fail closed

Everything runs (`app` is `'true'`, the other four `'false'`, `reason` starts with `fail closed` and the step logs a
warning) when the following hold. `tested_tree` is judged apart from these, on a push only:

- the event is not `pull_request` (push, schedule, `workflow_dispatch`, `pull_request_target`, `merge_group`);
- the event payload is unreadable or malformed (base or head not a commit, file count not a number, base repository
  not this one);
- the pull request has 300 or more changed files (the compare API lists at most 300), or more than 3000;
- the compare API fails, is unreachable, or answers without a usable file list;
- the listing has a different number of files from the pull request, or lists a file twice;
- there is no token, or any unexpected error.

The changed files come from `GET /repos/{repo}/compare/{base}...{head}` at the event's own base and head commits, so
a push that lands while the job runs cannot change what it reads. A file's diff is read only when its line counts
equal the `additions` and `deletions` the API reports for it, so a diff the API omitted or cut short makes that fast
path `'false'`.

If the job itself fails (the classifier checkout, a runner fault) its outputs are empty, the gated jobs are skipped,
and `ci-success` must fail. The pattern below does.

## Caller pattern

```yaml
jobs:
  changes:
    permissions:
      contents: read
    uses: rknightion/.github/.github/workflows/changes.yml@<sha> # vX.Y.Z
    with:
      version-files: |
        charts/app/Chart.yaml:$.version
      vended-paths: |
        .agents/skills/**
        # ...the list above

  # Lint and security jobs (actionlint, zizmor, privacy-sweep, ...) take no condition: they always run.

  # An application suite: skipped on the four fast paths.
  test:
    needs: changes
    if: needs.changes.outputs.app == 'true'
    runs-on: ubuntu-latest
    steps: []

  # A job that calls a hub reusable must also run when that reusable's pin moves, because a hub
  # change can break it. Match the quoted name inside the JSON list rather than fromJSON: the output
  # is empty when changes failed.
  image:
    needs: changes
    if: >-
      needs.changes.outputs.app == 'true'
      || contains(needs.changes.outputs.hub_workflows, '"container-publish.yml"')
    uses: rknightion/.github/.github/workflows/container-publish.yml@<sha> # vX.Y.Z

  ci-success:
    name: ci-success
    if: always()
    needs: [changes, actionlint, zizmor, test, image]
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions: {}
    steps:
      - name: Fail if any job failed or was cancelled
        if: contains(needs.*.result, 'failure') || contains(needs.*.result, 'cancelled')
        run: exit 1
      # A skipped job reports success. It counts as a pass only when changes succeeded and said
      # the application suites need not run.
      - name: Fail if an application suite was skipped without a verdict
        env:
          CHANGES: ${{ needs.changes.result }}
          APP: ${{ needs.changes.outputs.app }}
          SUITES: ${{ needs.test.result }} ${{ needs.image.result }}
        run: |
          if [[ "$CHANGES" != success || ( "$APP" != true && "$APP" != false ) ]]; then
            echo "::error::changes gave no verdict (result $CHANGES, app '$APP')"
            exit 1
          fi
          for result in $SUITES; do
            if [[ "$APP" == true && "$result" != success ]]; then
              echo "::error::the application suites had to run, and one ended $result"
              exit 1
            fi
          done
```

Rules:

- Gate only the caller's own application suites on `app`. Never gate lint, zizmor, privacy-sweep, ac-evidence or
  `ci-success`.
- A job that calls a hub reusable, or that reads the outputs of a job that does, must also run when that reusable is
  in `hub_workflows`.
- The `changes` job takes no `if:`: on a push it runs and answers `app: 'true'`.
- Keep the required check name: `ci-success` stays the single required check.
- Callers grant `contents: read` and nothing else (with `tested-check`, see Tested tree on a push). The reusable reads
  the compare and contents APIs and checks out this public repository. Its job declares no permissions, so it holds
  exactly what the caller's job grants: grant no write scope to it.

## Tested tree on a push

A push to the default branch normally runs everything: `app` is `'true'`. When the pushed commit is the merge of a
pull request whose CI already passed on the same tree, running the application suites again tests nothing new.
`tested_tree` says when that is so. It is off until the caller names, in `tested-check`, the checks that prove the
pull request was tested.

`tested_tree` is `'true'` only when all of these hold, each read at this run from the API:

1. The event is `push` to the default branch, not a branch creation, deletion or force push, and the
   default branch has an active `non_fast_forward` rule, so it only moves forward.
2. Exactly one pull request is associated with the pushed commit. It is merged into the default branch, from a branch
   of this repository (not a fork), with `merge_commit_sha` equal to the pushed commit, and its base branch was never
   changed (no `base_ref_changed` or automatic base change event).
3. For each `tested-check` name, the newest GitHub Actions check run of that name on the pull request head completed
   with conclusion `success`.
4. One of the following proves that the pushed commit's tree matches the tree those checks tested:
   - **Up-to-date head:** the previous branch head (the push event's `before`) is the pull request head or an ancestor
     of it, and the pushed commit's tree equals the pull request head's tree.
   - **Recorded test merge:** every passing `tested-check` check run belongs to one check suite whose newest
     `<caller> / classify` check run succeeded and recorded a `changes tested merge` notice annotation binding this pull
     request number and head commit to the test merge commit (`GITHUB_SHA` at `refs/pull/<number>/merge`), that test
     merge commit merges the pull request head, and its tree equals the pushed commit's tree.

Anything else, any API failure or missing permission, gives `'false'`, and `reason` (plus `tested_tree_reason` in the
job summary) says which condition failed.

Why this means the tree was tested: a `pull_request` run tests the synthetic test merge (`refs/pull/<number>/merge`) of
its head into the base branch as it was when the run started. When the pull request was up to date with `before` and the
base only moves forward (1), every earlier base the pull request could have been tested against is in the head too, so
its test merge had the head's tree. When the pull request was one or more commits behind `main`, `before` is not an
ancestor of the head and the head's tree differs from the pushed tree; recording the exact test merge commit from
`changes / classify` on the `pull_request` run lets the push verify directly that the Git tree SHA of that passed test
merge equals the pushed commit's tree SHA bit-for-bit. If even one file differs (for example because another commit
landed on `main` after CI ran), the tree SHAs differ and the push runs in full. Condition 3 reads the newest run, so a
re-run that failed, was cancelled or is still running gives `'false'`. A force-pushed head is a new head commit, with its
own runs.

### Which checks to name

Name `ci-success` and one application suite job that the fast paths skip, such as `test`. A pull request that took a
fast path (`docs_only`, `hub_pins_only` and the rest) passed `ci-success` without running its suites. Its suite's
check run concluded `skipped`, so `tested_tree` is `'false'` and the push runs the suites that the pull request did
not. Name a job's check run as GitHub shows it: the job's `name:`, or its id, and ` / ` between a calling job and a
reusable's job.

### Permissions

The job holds exactly what the caller's job grants. `tested_tree` needs `pull-requests: read` (the commit's pull
requests and the pull request's events) and `checks: read` (the check runs, check suite check runs and classify
annotations), besides `contents: read` (the compare and git commit APIs). The branch rules need only metadata, which
every token has. A private repository must grant them; a token without them gets HTTP 403, which is a `'false'`, not a
failure. Grant nothing else.

### Caller pattern

```yaml
jobs:
  changes:
    permissions:
      contents: read
      pull-requests: read
      checks: read
    uses: rknightion/.github/.github/workflows/changes.yml@<sha> # vX.Y.Z
    with:
      tested-check: |
        ci-success
        test

  # Skipped on the fast paths of a pull request, and on a push whose tree the pull request tested.
  test:
    needs: changes
    if: needs.changes.outputs.app == 'true' && needs.changes.outputs.tested_tree != 'true'
    runs-on: ubuntu-latest
    steps: []

  ci-success:
    name: ci-success
    if: always()
    needs: [changes, test]
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions: {}
    steps:
      - name: Fail if any job failed or was cancelled
        if: contains(needs.*.result, 'failure') || contains(needs.*.result, 'cancelled')
        run: exit 1
      # A skipped job reports success. It counts as a pass only when changes succeeded and said the
      # suites need not run: app 'false', or, on a push, tested_tree 'true'.
      - name: Fail if an application suite was skipped without a tested verdict
        env:
          EVENT: ${{ github.event_name }}
          CHANGES: ${{ needs.changes.result }}
          APP: ${{ needs.changes.outputs.app }}
          TESTED: ${{ needs.changes.outputs.tested_tree }}
          SUITES: ${{ needs.test.result }}
        run: |
          if [[ "$CHANGES" != success || ( "$APP" != true && "$APP" != false ) ]]; then
            echo "::error::changes gave no verdict (result $CHANGES, app '$APP')"
            exit 1
          fi
          if [[ "$TESTED" != true && "$TESTED" != false ]]; then
            echo "::error::changes gave no tested_tree verdict ('$TESTED')"
            exit 1
          fi
          must_run="$APP"
          if [[ "$EVENT" == push && "$TESTED" == true ]]; then
            must_run=false
          fi
          for result in $SUITES; do
            if [[ "$must_run" == true && "$result" != success ]]; then
              echo "::error::the application suites had to run, and one ended $result"
              exit 1
            fi
          done
```

Rules, besides those above:

- `ci-success` accepts a skipped suite on a push only when `changes` succeeded and gave `tested_tree` `'true'`. On any
  other event `tested_tree` excuses nothing.
- Gate on `tested_tree` only suites that the pull request's CI also runs. Never gate a job that publishes, deploys,
  releases or otherwise only runs on the default branch, and never gate lint, zizmor or `ci-success`.
- Keep `tested-check` set on `pull_request` runs as well as `push` runs (no event conditional around the input) so the
  `classify` job records the test merge commit for pull requests that are behind the default branch.
- Let pull request suite jobs check out the default `pull_request` merge ref (`refs/pull/<number>/merge`), not an
  explicit `head.sha` override, so the files they test match the recorded test merge commit.
- A check name another workflow or app also uses is still read only from GitHub Actions, but any workflow of the
  repository can write one. Keep the named checks unique.

What it does not catch:

- **A second pull request with the same head commit on another base.** Check runs belong to a commit, not a pull
  request, so the newest run of a named check may come from that other pull request, tested against its base. The
  required-check gate on the pull request has the same blind spot. Do not open two pull requests from one head.
- **What the pull request's workflows say.** A pull request runs its own workflow files, so it can change what its
  checks test. Review is the guard, as it is for the pull request's own required checks.

## Inputs it classifies on purpose, and the tests that pin them

| Input | Result | Test |
| --- | --- | --- |
| Grouped Renovate hub bump that also moves composite action pins (the fleet's usual shape) | `app` | `test_real_grouped_bump_with_composite_action_pins_is_not` |
| A composite action pin alone | `app` | `test_composite_action_pin_alone_is_not` |
| A pin bump plus a code file, or plus a `with:` change in the same workflow | `app` | `test_pin_plus_code_is_not`, `test_pin_plus_an_input_change_in_the_same_file_is_not` |
| A pin line that now calls a different reusable | `app` | `test_swapping_which_reusable_is_called_is_not` |
| A lookalike repository, a subdirectory, a tag or short ref, an uppercase SHA | `app` | `test_a_lookalike_repository_is_not`, `test_a_short_or_tag_ref_is_not` |
| An added or removed pin line, a changed indent, a step-level list entry | `app` | `test_an_added_or_removed_pin_line_is_not`, `test_a_pin_moved_to_another_indent_is_not`, `test_a_step_level_list_entry_is_not` |
| A pin-only diff from a person, another Renovate login or a fork | `app` | `test_another_author_or_a_fork_is_not` |
| A diff the API omitted or cut short | `app` | `test_a_file_without_a_diff_or_not_modified_is_not`, `test_a_cut_short_diff_is_not` |
| A dependency bump in a listed version file inside a release pull request, to any version or to exactly the version being released (JSON and YAML) | `app` | `test_dependency_bump_in_a_version_file_is_not`, `test_dependency_bump_to_exactly_the_release_version_is_not`, `test_json_dependency_moved_to_the_release_version_is_not`, `test_nested_yaml_version_moved_to_the_release_version_is_not` |
| A version line outside the named field or marker block, or a block whose start marker is in another hunk | `app` | `test_only_the_designated_field_counts`, `test_release_please_markers` |
| A JSON version file that cannot be read, has duplicate keys or lacks the field | `app` | `test_json_that_cannot_be_read_or_is_ambiguous_is_not` |
| A version file edited beyond its version numbers, or without the manifest | `app` | `test_non_version_change_in_a_version_file_is_not`, `test_version_files_without_the_manifest_are_not` |
| A rename into a vended path from a path that is not vended | `app` | `test_a_rename_from_outside_the_vended_paths_is_not` |
| A file name carrying newlines and `app=false` | `app` | `test_a_file_name_cannot_write_another_output` |
| An API error, an unreachable API, a short listing, 300 or more files, another event | fail closed | the `EndToEnd` tests |

What it does not catch, so the caller pattern has to:

- **A skipped job that depended on the moved reusable.** `hub_pins_only` says nothing about which caller jobs a hub
  change can break. That is why a job that calls a hub reusable, or reads its outputs, also gates on `hub_workflows`.
- **A vended or version file a gated job reads.** The globs are the caller's. A vended `.grafana/Dockerfile` that a
  gated job builds, or a changelog that a gated docs build renders, is skipped with the suite unless the caller leaves
  it out of the globs or does not gate that job.
- **Which commit a pin names.** The classifier checks the pin's shape, not that the SHA is on this repository's
  history, and a SHA from a fork of this repository resolves too. Renovate does not write one, the author must be a
  Renovate login, and zizmor's online impostor-commit audit is the check for it.
- **Who pushed later commits.** The author check reads the pull request's opener. A commit someone else pushes onto a
  Renovate branch is still read line by line, so the pull request stays `hub_pins_only` only if that commit too only
  moves pins.

## Renovate grouping

The fleet's Renovate group for this hub moves reusable workflow pins and composite action pins in one pull request. In
a repository whose workflows use a hub composite action (`bao-secret`, `broker-token`, `setup-just`), that pull
request is not `hub_pins_only` and everything runs, which is correct: a composite action runs inside the caller's own
jobs. Putting composite action pins in their own Renovate group would let the reusable workflow pins take the fast
path; that is a Renovate configuration change, not a change here.
