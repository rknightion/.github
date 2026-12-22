# Acceptance evidence check

The reusable workflow `.github/workflows/ac-evidence.yml` fails a pull request that closes an issue
without showing evidence: either one `Evidence:` line, or a table with a row for every acceptance
criterion (AC) of that issue. Whether a proof really proves
its AC is a reviewer's call; the check only enforces shape. The checker is
`scripts/ac-evidence/ac-evidence-check.mjs`, its tests sit beside it.

Provenance: ported from a private project's checker with its rules, messages and exit codes kept.

## What it checks

A pull request that closes an issue passes with one line of its own, outside an HTML comment, that
starts `Evidence:` and carries text with a letter or digit after it, for example
`Evidence: just check exit 0 on the head`. With such a line the table is not read, and the check fails
only when a closed target is in another repository the caller does not list (see
"Issues in another repository"), is a pull request, or cannot be read.

Without an `Evidence:` line, for each issue the pull request body closes, the checker reads that
issue's `- [ ] ACn text` list and fails when:

- the body has no "Acceptance evidence" table, or the table is empty;
- the rows do not match the issue's list in number, AC number or exact text (whitespace is normalised);
- a row's evidence class is not `code`, `live` or `browser`, or its proof is empty;
- a proof cites a repository path (a backticked path) that is not in the pull request head commit. A
  backticked span with spaces counts as a path too (`docs/Release Notes.md`), unless it reads as a
  command: a word starting with `-`, or a first word with no slash while a later word has one
  (`go test ./internal/...`). Write other non-paths without backticks;
- the issue is in another repository (the job's token reads the caller's repository only), is a pull
  request, or has no readable AC list.

Pull requests from forks are exempt from everything here (see the caller section below).

With `enforce-all-prs: true` a pull request that closes nothing must carry either a `Refs #N` line (also accepting `Ref`, `owner/repo#N`, or a GitHub issue URL) or `Task: none, <reason>` on a line of its own. With `false`, a pull request with no closing keyword is not
checked at all (the default). Public repositories get outside and bot pull requests, so they keep `false`; a private repository with no outside contributors sets `true`.

Every checked non-bot pull request (one that closes an issue, or any pull request when `enforce-all-prs` is `true`) must also carry a `Review:` line on a line of its own outside HTML comments: either a named reviewer (`Review: codex` or `Review: <who>, <why>`) or `Review: none, <why>` with a reason. Bare `Review: none` fails. Automated bot pull requests (GitHub `Bot` accounts, `*[bot]` logins, the configured `release-please-author` and release-notes overflow bodies) are exempt.

A pull request that carries a closing keyword (`Closes`, `Fixes` or `Resolves`) is also checked against its changed file list from the pull request files API and fails if any added, changed, deleted or renamed path is under `.github/workflows/` or `.github/actions/` (failing closed if the file list cannot be read or reaches GitHub's 3,000-file truncation limit). Workflow and action pull requests use `Refs #N` or `Task: none, <reason>` instead and close the issue manually after proving on a real caller.

The checker reads closing keywords in the pull request body only. GitHub also closes an issue on merge
through paths the checker never sees, so with `enforce-all-prs: false` a pull request that closes an
issue only through one of these is not checked at all (with `true` it passes on a `Refs #N` or `Task: none` line):

- a closing keyword in the squash or merge commit message, which can differ from the body;
- an issue linked to the pull request in the Development sidebar;
- a closing keyword the checker reads as commented out: it removes every `<!-- ... -->` before
  looking and does not know about code fences or inline code, so a `<!--` inside a code block hides
  everything up to the next `-->`, a keyword outside the block included. A keyword inside a code block
  that no comment hides is read and owes evidence.

Treat an issue closed through any of these as closed without checked evidence.

The body is read live from the API (a re-run of a job keeps the original event payload, so the payload goes
stale after an edit), parsed as data, and printed only through an escaped workflow annotation. It never
reaches a shell. After editing the body, re-run the job.

## What binds the judge

The checker is not read from the caller's repository. The reusable workflow checks out
`rknightion/.github` at `job.workflow_sha`, the commit of the reusable the caller named in
`uses: ...@<release SHA>`, and runs the script from there.

This binds the checker to whatever the caller names. It does not stop a pull request from changing the
caller: on a `pull_request` event the caller workflow file comes from the PR head, so a PR can repoint
`uses:` or replace the job with a stub that is also called "Acceptance evidence". The binding is enforced
outside the workflow:

- `tracker close --pr` accepts only a GitHub Actions run whose workflow run references
  `rknightion/.github/.github/workflows/ac-evidence.yml` at a commit on this repository's `main`, whose
  check run is a job of that workflow run, and which carries this workflow's
  `Acceptance evidence binding` notice naming that pull request and its head commit. Check runs belong to
  a commit, not a pull request, so without the notice a second pull request at the same head could lend
  its passing run to the first. It also refuses a PR that changed `.github/workflows` or
  `.github/actions`.
- The check is a required status check in a branch ruleset, so a pull request cannot merge while it
  fails. That does not bind GitHub's own `Closes #N` auto-close to this checker: a PR that edits the
  caller can supply a stub job with the same check name, merge, and GitHub closes the issue. The tracker
  refuses such a PR when it closes the issue itself, so a PR that changes `.github/workflows` or
  `.github/actions` must not carry a closing keyword; the owner reviews it and closes its issue by hand.

Bumping the pin (Renovate does it) is how the checker changes.

The job fails on any event other than `pull_request`, so a skipped job can never stand in for a
pass. Before bumping a caller whose workflow also runs on `push`, `merge_group` or
`workflow_dispatch`, put `if: github.event_name == 'pull_request'` on its calling job, and make its
`ci-success` sentinel accept `skipped` for this job only off a pull request.

## Caller

Create a caller workflow in the calling repository from this example (do not copy the reusable workflow itself) and pin it:

```yaml
name: acceptance-evidence

on:
  pull_request:
    types: [opened, reopened, synchronize, ready_for_review]

permissions: {}

jobs:
  ac-evidence:
    permissions:
      contents: read
      issues: read
      pull-requests: read
    uses: rknightion/.github/.github/workflows/ac-evidence.yml@<release SHA> # vX.Y.Z
    # A caller workflow that also triggers on push, merge_group or workflow_dispatch adds
    # `if: github.event_name == 'pull_request'` here: the reusable fails on any other event.
    # with:
    #   enforce-all-prs: false         # default; a private repo with no outside contributors sets true
    #   release-please-author: ''      # see below
    #   external-issue-repos: example-org/tracker  # see "Issues in another repository"
    #   runs-on: ubuntu-latest         # a private m7kni caller passes a self-hosted label
```

The example leaves out `edited`: it fires on every title, body or base-branch change and, with
`cancel-in-progress`, cancels the run a push just started. The checker reads the live body, so after
fixing the body re-run the check (`gh run rerun`) or push.

A pull request from a fork is not checked: the job passes without reading the body, whatever
`enforce-all-prs` says, so outside contributors need no evidence or `Review:` line. Its closing keywords
still close issues on merge, so the maintainer's review is the only check. A branch in the repository
itself (maintainers, agents, Renovate, release-please) is checked as above.

The caller's permissions block must grant `contents: read`, `issues: read` and `pull-requests: read`. A
called workflow is capped by its caller and validated at startup, so a missing one is a `startup_failure`
with no log.

### Repository settings the caller needs

- A branch ruleset on the default branch listing the check as a required status check, alongside the
  repo's aggregator (see "The check name" for the name to require).
- Allow auto-merge enabled (Settings, General), because everything lands by pull request with
  `gh pr merge --auto --squash`, which waits for the required checks.

### Inputs

| Input | Default | Meaning |
| --- | --- | --- |
| `enforce-all-prs` | `false` | Every pull request needs a Closes target with evidence, a `Refs #N` line, or `Task: none, <reason>`. `false` checks only pull requests that close an issue. |
| `release-please-author` | empty | Login of the release-please account (for example `github-actions[bot]`). When release-please replaces an oversized release body with its one-sentence overflow notice, that body counts as `Task: none` only from this account on the `release-please--branches--main` branch. Empty never accepts it. |
| `external-issue-repos` | empty | Other repositories whose issues a pull request here may close, as `owner/repo` names separated by spaces, commas or newlines. See "Issues in another repository". |
| `runs-on` | `ubuntu-latest` | Runner label. |
| `harden` | `false` | Deprecated, no effect: harden-runner is no longer run. Still accepted so callers that pass it keep starting. |
| `node-version` | seeded in the fleet image | Node for the checker, installed only when no Node 22 or newer is on `PATH`. |

When `enforce-all-prs` is `false` and the live pull request body has no closing keyword, the job passes
after reading the body, before any checkout or Node setup. The check and job names do not change.

A release pull request carries its `Task: none` line through release-please's footer. In
`release-please-config.json`:

```json
"pull-request-footer": "Task: none, release-please release pull request"
```

### Issues in another repository

The job's token reads the caller's repository only, so a closing target in any other repository fails by
default. List a repository in `external-issue-repos` to accept its issues:

```yaml
    with:
      external-issue-repos: example-org/tracker
```

- The pull request needs an `Evidence:` line. The table form cannot be matched without reading the issue,
  so a table alone fails for such a target.
- The issue is not read, and the log says so. The check does not prove that it exists, is open or is an
  issue and not a pull request. A reviewer checks the target.
- Names are compared without regard to case. An entry that is not `owner/repo`, a wildcard included, fails
  the check whenever the checker runs.
- Every other rule still applies: an unlisted repository is refused, and a change to `.github/workflows/`
  or `.github/actions/` must not carry a closing keyword. The caller's own issues are always read, even if
  its name is in the list.
- The caller's workflow file shows the list, so a public caller must not name a private repository.

### The check name

The called job is named `Acceptance evidence`. GitHub joins the caller's job name and the called job's name
with ` / `, so with the caller above the check run is `ac-evidence / Acceptance evidence`. A caller job
`name:` replaces `ac-evidence` in that prefix. The name is never exactly `Acceptance evidence` when the
workflow is called: anything looking for the check run must match the suffix ` / Acceptance evidence`.
Require the check run by its full name (`ac-evidence / Acceptance evidence` for the caller above) in the ruleset, so a stub job with another name does not satisfy it; an aggregator job that `needs:` the caller job is an additional gate, not a substitute. A stub that copies the full name still satisfies the ruleset; see "What binds the judge".

## Pull request template

Enrolled repositories receive it from the vend sync (`vended/README.md`, "Pull request template"); to copy it by hand, copy `docs/ac-evidence/pull_request_template.md` to the caller's `.github/pull_request_template.md`.
The block between its `BEGIN vended` and `END vended` markers is the same text as `vended/pull-request-block.md`, and a test keeps them identical. Its example row fails the check until it is replaced, and the template's own guidance comment is not read
as a closing keyword. `docs/ac-evidence/acceptance-evidence.instructions.md` is an optional reviewer
instruction file (`.github/instructions/`) that asks a review agent to judge each proof.

## Issue format

Acceptance criteria live in the issue body under a heading `Acceptance criteria` (any level), one criterion
per line, numbered 1..n without gaps:

```markdown
### Acceptance criteria

- [ ] AC1 A pull that hits a rate limit records the retry-after in its run summary
- [ ] AC2 `just check` passes
```

A wrapped criterion may continue on following lines. A checkbox line that looks like a criterion but is not
in this exact form is an error, never silently skipped. Without the heading the whole body is read.

### Closing forms

This is the one description of what counts as closing an issue. The check and any instructions that
mention it point here, and `scripts/ac-evidence/ac-evidence-check.test.mjs` fails if the parser disagrees
with the two blocks below.

A closing form is one keyword, then the issue, on a single line outside an HTML comment. The keyword
is `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves` or `resolved` in any
letter case, not glued to a preceding word, optionally followed by a colon. Spaces or tabs separate
it from the issue, which is `#N`, `<owner>/<repo>#N` for any owner or the issue's
`https://github.com/<owner>/<repo>/issues/N` address (`http` is read too). A number followed by a letter
or digit is not a number. An issue in a repository other than the caller's is refused unless the caller lists
that repository in `external-issue-repos`: close it from a pull request there.

Each of these closes an issue:

```text
Closes #12
closes some-owner/some-repo#12
Fixes: #12
fixed #12
RESOLVES #12
Resolve:  #12
Close #12
Resolved some-owner/some-repo#12
Fix https://github.com/some-owner/some-repo/issues/12
Closes http://github.com/some-owner/some-repo/issues/12
```

None of these closes an issue:

```text
Closes #N
Closes #12abc
unclosed #12
Disclosed #12
Closing #12
Fixing #12
Closes 12
Closes: nothing yet
Related to #12
```

## Tests

```bash
just test
```

runs `node --test scripts/ac-evidence/ac-evidence-check.test.mjs`. Node 20 or newer; no dependencies.
