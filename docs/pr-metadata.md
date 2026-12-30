# Packed pull request metadata checks

`pr-metadata.yml` runs acceptance evidence, privacy sweep, opt-in repository hygiene, opt-in dependency review, arbitre (`--profile correctness`, under the `check-actionlint` input name) and Zizmor on one runner. It reports failures on the named steps and fails the job if any enabled check fails. Independent checks continue after a failure so a reviewer can see every result.

```yaml
pr-metadata:
  if: github.event_name == 'pull_request'
  permissions:
    contents: read
    issues: read
    pull-requests: read
  uses: rknightion/.github/.github/workflows/pr-metadata.yml@<release-sha>
  with:
    runs-on: ubuntu-latest
    skip-docs-only-lint: true
```

Call this once per workflow and pin the release SHA. Trigger the caller on `opened`, `reopened`, `synchronize` and `ready_for_review`, not `edited`: an `edited` event fires on every title, body or base-branch change and, with the reusable's `cancel-in-progress` group, cancels the run a push just started. After fixing a PR body, re-run the job or push. A retarget does not restart the check either, so push or run `gh pr update-branch` after one. The job reads the live body through the existing acceptance checker. It runs pinned checker sources from a separate checkout and neither executes a script from the PR tree nor needs a write token. It sets up Python 3.15 with `actions/setup-python` when Python is needed and fails closed below 3.15. The `harden` input is deprecated and has no effect; harden-runner is no longer run.

`check-privacy`, `check-actionlint` and `check-zizmor` default to true. `check-dependency-review` defaults to false; when enabled, it runs `actions/dependency-review-action` with read-only permissions (`comment-summary-in-pr: never`, `fail-on-severity: high`), skipping only when the complete diff shows no change touching a dependency manifest, lockfile, Dockerfile, Compose file, Terraform file, Dependabot config, workflow or action (failing closed on renames, gitlinks or symlinked inputs). `check-repo-hygiene` defaults to false; when enabled, it checks the pull request's merge-base diff and rejects newly added root `Makefile` files, newly added `scripts/*.sh` scripts, tracked files under `codex/` (deletions are allowed), em or en dashes in newly added lines of `.md` files (except skills under `vended/skills/` or `.agents/skills/` and the generated root `CHANGELOG.md`, which a pull request cannot reword), and the [weak test habits](#weak-test-habits). `check-backlog` is deprecated and has no effect; callers that still pass it keep starting. `strict-addresses` defaults to false. All checks share one pull request head checkout (`head`), keeping the pinned checker sources in their own sibling checkout (`judge`). The workflow correctness check (`check-actionlint`, running `arbitre --profile correctness`) runs on all changes by default. Zizmor uses `.github/zizmor.yml` from that checkout when present, with a pinned default policy otherwise. Set `zizmor-config` to choose a different relative path. A custom policy selects Zizmor even when its files have Markdown names.

With `skip-docs-only-lint: true`, the job skips Zizmor only after a complete diff from the unique merge base shows changes exclusively to ordinary Markdown files at the root or under `docs/`. Zizmor runs when the diff is unavailable, a submodule commit changes, a move touches a lint input, or a policy or collected YAML input is symlinked. With `skip-actionlint-without-workflow-changes: true` (default `false`), the job skips the correctness check only after the same complete diff shows no change touching `.github/workflows/`, `.github/actions/`, `.github/arbitre.yml`/`yaml`, `.github/actionlint.yml`/`yaml` or any `action.yml`/`yaml` (including renames and symlinked inputs). These checks use both sides of renames and include gitlinks even when `.gitmodules` asks Git to ignore them. Backlog freeze needs a complete list and fails if it cannot resolve one.

This workflow is for PRs and uses Zizmor annotations. Retain the Zizmor push caller for SARIF uploads and retain any existing required check context until adoption is verified. `check-acceptance` defaults to false. Set it to true for parallel evaluation with the existing `ac-evidence.yml` check. `enforce-all-prs`, `release-please-author` and `node-version` have the same meanings and defaults as in the standalone check, and pull requests from forks are likewise exempt from acceptance evidence. The standalone `external-issue-repos` input is not available here, so this job refuses a closing target in another repository. The issue tracker validates `ac-evidence.yml` provenance and does not yet recognize the packed job for closure. Keep the standalone check for any caller that relies on acceptance-evidence closure.

## Weak test habits

`check-repo-hygiene` also reads the lines a pull request adds. Existing lines are left alone. A moved file counts as new, because the check does not follow renames.

| Fails | Passes | Exception name |
| --- | --- | --- |
| A `MagicMock` call in a `.py` file with no spec | `spec=`, `spec_set=`, a first positional spec, or `create_autospec` | `unspecced-mock` |
| A test line naming `owner/repo@vN` or `owner/repo@<commit SHA>` | A check of the pin's shape, such as a regular expression | `test-pin` |
| A test line with a string of at least 30 characters and four words that also appears in a workflow, an action or a Markdown file | Wording the test owns | `copied-wording` |

A test file is one named `test_*.py`, `conftest.py`, `*_test.*`, `*.test.*` or `*.spec.*`, or a code file under `test/`, `tests/` or `__tests__/`. Files under `fixtures/` and `testdata/` are not tests. The copied wording check runs only on test files that mention a `.yml`, `.yaml` or `.md` file or `workflows`, and compares single-line strings as written.

To name an exception, for example a deliberate security pin, put `hygiene-allow: <name> <reason>` in a comment on the flagged line, or in a comment line directly above it. The reason is required. When the runner's Python cannot parse a file, put the exception on the `MagicMock(` line or directly above it.

```python
# hygiene-allow: test-pin this release was compromised and must never return
BANNED = "example/action@v1"
```
