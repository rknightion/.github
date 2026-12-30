# Fleet repo-settings standard

Every repo owned by `rknightion`, `m7kni`, `BroTEK-Solutions` and `trustheader` is held to one declared standard.
`repo-settings-standard.json` is the machine-readable source; this file explains each value.
`align-repo-settings.py` applies it: a human runs it in waves, and the homelab-jobs runner runs the same script every
6 hours, posting to `github-notify` only when it changed something.

```bash
uv run --locked python fleet/align-repo-settings.py --dry-run                  # full report, writes nothing
uv run --locked python fleet/align-repo-settings.py --owner m7kni --dry-run    # one owner
uv run --locked python fleet/align-repo-settings.py --repo rknightion/cf2otel   # one repo, for real
uv run --locked python -m unittest discover -s fleet -p 'test_*.py'            # decision-logic tests
```

Changes under `fleet/` never cut a hub release (`exclude-paths` in `release-please-config.json`):
no caller pins this code, and homelab-jobs runs the aligner from `main`. A release there would only send a
no-op bump PR to every caller.

The weekly workflow no longer compares settings with the fleet majority. It runs `pin-drift.py`
to report stale hub pins in public, active, non-fork repositories for every owner in the standard.

## Profiles

| Profile | Which repos | Rulesets | Security | 
|---|---|---|---|
| `oss` | every public repo | `main` (gated or base) + release tags | full free public set |
| `private` | m7kni private repos (Team plan) | `main` (gated or base) + release tags | via the org code security configuration |
| `personal-private` | rknightion private repos, BroTEK and trustheader private repos (Free plan) | none | none (not available) |
| `scratch` | `scratch_repos` in the JSON: disposable fixtures and demos | none | none |

Forks and archived repos are skipped entirely. Membership is derived at run time from owner,
visibility and plan, so a new repo is picked up with no edit here.

## General settings

- Merge, squash and rebase are available in every profile. Use a merge commit to preserve a
  reviewed series and its commit SHAs; rebase preserves separate commits with rewritten SHAs.
  Existing linear-history requirements still prevent merge commits.
- Squash retains commit message = PR title with a blank body. The shared release-PR auto-merge
  workflow defaults to squash; dependency automation should explicitly select squash so release notes containing
  `BREAKING CHANGE` do not enter commit bodies and trigger false major bumps. For merge or
  rebase, review the individual commit messages as release input and use a concise merge message.
- `delete_branch_on_merge` and `allow_update_branch` on.
- Repository Projects, downloads and sponsorships off. Work is tracked on each owner's own
  Project; the repo-level Projects tab is not used.
- Wiki and discussions off, **unless they have content** (a wiki with pages, any discussion). The
  aligner never hides content; it reports that it kept the feature on.
- Issues on everywhere. Rob kept them on for private repos too: Renovate's Dependency Dashboard
  issue lives there, and turning the tab off is not worth losing it.
- `allow_auto_merge` is on **only** where the default branch is gated by required checks.
  Renovate's `platformAutomerge` relies on the ruleset as its gate; auto-merge without one merges
  a Renovate PR before CI runs.
- m7kni: `web_commit_signoff_required` stays on (org-enforced), and private-repo forking is org
  policy, so the aligner leaves `allow_forking` alone there.

## Labels

The `labels` block declares `managed` definitions, `renames` from legacy names to managed names,
`keep` names or globs, and `repo_local` names that are protected only in a specified repository.
Use a private copy of the standard for private exceptions. Older custom standards with no `labels`
block do not reconcile labels.

An ordinary run, including a scheduled run, creates or corrects managed labels and prunes unused
labels outside the managed set and protected lists. It never renames labels or moves assignments.
It keeps and reports stray labels still assigned to an issue or pull request, open or closed. A
legacy alias with no assignments can be pruned, but a case-only variant occupies the managed name
and is left for deliberate migration. Archived managed labels and aliases with an archived source
or destination are reported and kept.

Before each prune, including in `--dry-run`, the aligner re-reads assignments and the label
definition. Changes or uncertain reads stop the label pass for that repository. GitHub does not
make these reads and the delete atomic, so a concurrent write can still race the deletion. The
check covers assignments on issues and pull requests, not use in automation or discussions. Add
needed names to `keep` or `repo_local` before running.

To rename a label or move its assignments to another label, preview a deliberate migration with
`--dry-run --migrate-labels --repo owner/name --standard <reviewed-standard-path>`. Only one
eligible repository and an explicit complete standard are accepted. The standard should contain
only aliases reviewed for that repository. Apply the migration only while other label writers are
paused.

## Rulesets

No repo uses legacy branch protection, and none should.

**`main`** targets the default branch, admin bypass `always` (so Rob can still push straight to
main on a repo with no LOOP.md or another tracker), deletion and force-push blocked. It is **gated** when `ci-success` has reported recently
(default branch or a recent PR head) or the ruleset already requires other checks: then it also
requires a PR (0 approvals, merge, squash or rebase) and the `ci-success` check (GitHub Actions app,
non-strict; the check is bound to the GitHub Actions app, so no other app or commit status can
satisfy it). Otherwise it is **base**, and the repo is reported as `needs-aggregator`.

Every `pull_request` rule the aligner reconciles sets `require_extra_approval_for_unattributed_changes`
to `false`, so a pull request the Copilot cloud agent opens without a human author merges on the
same terms as anyone else's (0 approvals, `ci-success`). GitHub's default is `true`, which adds one
required approval to those pull requests only. The Copilot setting "Require approval for workflow
runs" is separate, has no API and stays on: CI on Copilot's pushes still waits for a person to
approve the run. Fork pull request approvals are unchanged (see Actions).

Gating on a check that never reports blocks every merge permanently, which is why `ci-success` is
only added once it has been seen. A repo moves from base to gated on its own once its aggregator
lands.

Rulesets are reconciled as a **floor**: required rules, checks and bypass actors are added, never
removed. Per-repo extras survive, for example portina-iac's Integration bypasses and linear
history, meraki-dashboard-ha's `validate-success`, or brewmdm-control-plane's eleven named checks.

### Adding the PR metadata check

`required_check.metadata` names a second required check, `pr-metadata-success`. It is the aggregator
job of a repository's separate `PR metadata` workflow, which carries the acceptance-evidence check,
so editing a pull request body reruns that workflow and not the heavy CI.

Every run (scheduled, owner-wide or one repository) adds it to a `main` ruleset gated on
`ci-success` once a check run of that name from the GitHub Actions app has reported in the same
window as `ci-success`: a recent default-branch commit or the head of a recently updated pull
request. It is bound to the Actions app and treated as a floor like `ci-success`: never removed, and
an existing entry bound to another app is rebound. A repository not gated on `ci-success` never
gets it, and one where it has not reported gets nothing and no finding. The metadata check is read in its own query: check suites from the GitHub Actions app on the
heads of the most recently updated pull requests, because the workflow runs on pull requests only
and a busy commit carries more suites from other apps than the `ci-success` query can read. A
gated ruleset that already requires the check needs no query.

A repository moves to it in one change: add the metadata workflow (without an `edited` trigger), and drop `edited` and the moved
jobs from the heavy workflow. Until the next aligner run after the check first reports, the evidence
check runs on every pull request but is not yet required.

**Tracker repos are the exception.** A repo whose `LOOP.md` on the default branch declares
`tracker: github`, or has no `tracker:` key (which means github), lands its people's and agents' changes by pull request. The writers listed for it
in `tracker_bypass_allow` below (machine writers, and the admin role only where explicitly flagged)
are the sanctioned direct pushers; any other bypass actor
already on its rulesets keeps working until a human removes it, and is reported (below).

A repo with no `LOOP.md` is not a tracker repo unless `rulesets.pull_request_repos` names it, and keeps the admin's `always`
bypass. That list is for public repositories that land by pull request but publish no `LOOP.md`, because
their maintainer's run notes are private: today the three `trustheader` repositories. A listed repo is treated
exactly as a tracker repo. Its rulesets start once it is public, since a private repo on a Free plan can
have none, and its required checks need no entry of their own: `ci-success` and `pr-metadata-success` are
each added once they have reported there (above).

On a tracker repo the aligner adds no admin bypass and removes the standard's own one from every
default-branch ruleset, except as `tracker_bypass_allow_admin` below allows for a flagged repo. Any other bypass actor is left in place and reported as `tracker-bypass`
for a human to decide. The admin role then goes back on at `pull_request` only (below), so a pull
request can still be merged past a failing check. The key is read the way agent-docs `loop-lint` reads them (opening
`key: value` lines before the first `## `, fences skipped). An unreadable `LOOP.md` stops the
rulesets pass for that repo rather than guessing.

`rulesets.tracker_bypass_actors` in the JSON is the escape route every tracker repo keeps: today the
admin role (`RepositoryRole` 5) at `bypass_mode: pull_request`. GitHub's "For pull requests only"
bypass requires the actor to open a pull request and then lets them merge it past the ruleset's
pull-request and status-check rules; it never lets them push to the branch. So a red, stuck or
misconfigured required check never strands a pull request, while a direct push, a force-push and a
branch deletion stay refused for everyone. Because the actor cannot push, the history rules need no
split for it: it is ensured on every default-branch ruleset that has any rule besides `deletion` and
`non_fast_forward` (a ruleset with only those has nothing a merge can hit, and gets none), the
standard's own target included, conflict rulesets too, and an existing `always` admin entry is narrowed
to `pull_request`. It is never reported as `tracker-bypass`. A repo whose `tracker_bypass_allow` lists
the same actor (`m7kni/rkps-awsinfra`'s flagged admin) keeps that entry instead. Every entry needs
exactly `actor_type`, an integer `actor_id` and `bypass_mode`, which must be `pull_request`; the
aligner exits 2 otherwise. Bypassing is a deliberate act: the merge box says it bypasses the rules, and
the audit log records it.

`rulesets.tracker_bypass_allow` in the JSON is the per-repo exception to that: writers that keep
pushing straight to `main` after a repo's issues and agents move to GitHub. A bypass covers a whole
ruleset, not one rule, so a writer on a ruleset that also blocks deletion and force-push could delete
or rewrite `main`. For a listed tracker repo the aligner sorts every default-branch ruleset (a push
has to clear each active one separately). It removes the standard admin bypass from each as for any
tracker repo, except that on a repo flagged in `tracker_bypass_allow_admin` the admin role is a listed
actor: it is ensured where listed actors are ensured, and left exactly as found on a conflict ruleset:

- **History rules only** (`deletion`, `non_fast_forward`) or no rules: it never blocks a
  fast-forward push, so no writer needs to bypass it and none is added. One with history rules
  keeps them, and a listed actor found on it is removed, since it would be exempt from them; one
  with no rules keeps any other listed actor already on it. Either kind loses the admin bypass, a
  flagged one included, since nothing there needs bypassing. A repo with no CI, whose `main`
  is just the base floor, ends up here: `main` binds everyone and nothing else is needed.
- **Other rules, no history rules** (a pull-request or check ruleset): each listed actor (type, id
  and `bypass_mode`) is ensured on it.
- **Other rules and history rules, on refs the companion fully covers** (`~DEFAULT_BRANCH`, or
  `refs/heads/<default>` for the repo's real default branch): split. `deletion` and
  `non_fast_forward` move to the companion history ruleset and the listed actors are ensured.
- **Other rules and history rules, also on other refs:** the listed actors are **not** added and
  it is reported as `tracker-bypass-allow-conflict` for a human to split. A listed actor already on
  it (the admin role too, where flagged) is left exactly as found, `bypass_mode` included, since the
  aligner never widens or removes a bypass on a ruleset that can block a push, and is named in that
  finding. The standard's own target ruleset is judged with its history floor, so on
  a wider target this is the conflict case.

The companion history ruleset exists only when something is split, and is written **before** any
history rule moves, so the branch is never without them. It targets only `~DEFAULT_BRANCH`, holds
exactly `deletion` and `non_fast_forward`, is active, and has **no bypass actor at all** (not the
admin, not the writers). The aligner uses, in order: a ruleset named by `rulesets.history_name`
(`main-history`) that targets exactly `~DEFAULT_BRANCH` with no excludes (the aligner owns that name
and keeps it in shape whenever it exists); else an existing history-only ruleset on exactly
`~DEFAULT_BRANCH` under any other name, such as a hand-made `main-integrity`, which is adopted under
its own name rather than duplicated; else it creates `main-history`. Only a ruleset whose rules are
`deletion` and/or `non_fast_forward` is ever adopted. Adopting one removes its bypass actors, and the
change line names them. A `main-history` that targets anything else, or carries any other rule (a
review requirement, a check), is never adopted or rewritten as the companion, is reported as
`tracker-history-ruleset`, and then nothing is split; if it still targets the default branch it is
sorted like any other ruleset above. Its rules are never moved or removed, but its bypass list is
handled by those cases: an unflagged admin bypass is removed, and if it can block a push and has no
history rules (a review requirement alone, say) the listed writers are added to it.

A ruleset that reaches the default branch only through a wider pattern (`~ALL`, `refs/heads/*`) is
outside the aligner's default-branch set and is never changed. On a listed tracker repo, an active one
that can block a push is reported as `tracker-bypass-allow-unreached`: the listed writers are not on
it, so their pushes may be refused until a human adds them or narrows it. Patterns are matched as
GitHub does, with Ruby's `File.fnmatch` and `FNM_PATHNAME`: `*`, `?` and `[...]` never cross `/`;
`**/` matches zero or more whole segments, while `**` anywhere else is a plain `*` (so `refs/**` does
not reach `refs/heads/main`, but `refs/**/main` does); a segment starting with `.` needs an explicit
`.`. A malformed pattern matches nothing.

Every entry needs exactly `actor_type` (`Integration`, `RepositoryRole` or `Team`), an integer
`actor_id` and `bypass_mode` (`always` or `pull_request`); `rulesets.history_name` is always
required. The standard admin bypass
(`RepositoryRole` 5) is refused unless the repo is also named in
`rulesets.tracker_bypass_allow_admin`. GitHub rulesets have no per-user bypass, so this is the only
way to keep the owner's own direct pushes on a tracker repo; it lets every repo admin push. A repo
in that list must list the admin bypass. The aligner validates both keys before doing anything and
exits 2 on a malformed entry. Listed actors are not reported as `tracker-bypass`; any unlisted actor
is left in place, so it can still push directly, and is reported as `tracker-bypass` for a human to
remove. The list never applies to a repo that is not listed, or to a listed repo before its
`LOOP.md` declares `tracker: github`. An `Integration` actor's id is the GitHub App id, not its
installation id: run `gh api apps/APP_SLUG --jq .id` with APP_SLUG replaced by the App's slug.
Current entries:

| Repo | Actor | Why |
|---|---|---|
| `m7kni/gc-gitsync-m7kni` | `rknightion-token-broker` (Integration 4520356) | producer repos' dashboard publish jobs push synced dashboards |
| `m7kni/gc-gitsync-m7kni` | `grafana-cloud-gitsync-rk` (Integration 3512185) | Grafana Git Sync commits UI saves straight to `main` |
| `m7kni/rkps-awsinfra` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | the owner keeps pushing straight to `main` |
| `m7kni/rkps-awsinfra` | `rknightion-renovate` (Integration 3107245) | Renovate branch automerge |
| `m7kni/rkps-awsinfra` | `rknightion-token-broker` (Integration 4520356) | the updatecli pipelines push through a broker-minted token |
| `m7kni/rob-knight-com-site` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `m7kni/m7kni-net-site` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `m7kni/m7kni-com-site` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `m7kni/brewmdm-docs` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `m7kni/renovate-config` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `m7kni/notesbackup` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `m7kni/ci-fleet` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `rknightion/avatars` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `rknightion/write-as-rob` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |
| `rknightion/teamsdemo-scripts` | admin role (RepositoryRole 5), flagged in `tracker_bypass_allow_admin` | direct-to-main repo (below) |

**`tracker_bypass_allow_admin` is the fleet's direct-to-main list.** Rob and agents working for him
commit interactive work in these repos straight to `main` instead of opening a pull request, because
their pull request CI adds little (a site or docs build, or none at all). Each one says so in its own
`AGENTS.md`, and the agent rules point here for the list. A loop there still lands by pull request.
A repo that is not yet `tracker: github` is listed in advance: until then the standard admin bypass
(`always`) already lets the admin push, and the entry keeps that working after the cutover. Adding a
repo means an entry in both keys and a line in that repo's `AGENTS.md`.

**Admin bypass on a tracker repo.** The aligner narrows the admin bypass to pull requests only
(`tracker_bypass_actors`) and, for a listed repo, adds the allowed actors. On a repo in `tracker_bypass_allow_admin` the admin bypass is instead
kept or added on rulesets the listed actors go on and kept as found on a conflict ruleset; it is
removed from history-only rulesets and from rulesets with no rules at all.

Every active default-branch ruleset counts as a gate. The standard is reconciled onto one ruleset,
chosen in this order: an active one already requiring `ci-success` (the one named `main` first),
the active one named `main`, the first active one, else (none active) the first. The admin bypass is
only added to the aligner's own ruleset (named `main`, or one it creates) or a repo's only
default-branch ruleset, never to a second ruleset someone made without it, such as a migration's
no-bypass pull-request ruleset before `LOOP.md` declares `tracker: github`. On a non-tracker repo,
if the aligner does not own the target and it has neither admin bypass nor a pull request rule,
the aligner reports `ruleset-pr-held` instead of adding the pull request rule. Required checks
and the history rules are still reconciled.

`ungated_repos` in the JSON stay on base deliberately (no pull_request CI): rkps-awsinfra,
portina-site, agent-docs.

**`release-tags`**, on every repo with `release-please-config.json` or `.release-please-config.json`
at the repo root, and on every repo listed in `rulesets.release_tags.repos` (currently
`rknightion/mq-exporter-dist` and `rknightion/opnsense-plugin-alloy`):
`refs/tags/v*` and `refs/tags/*-v*` cannot be deleted or moved, no bypass. Including `*-v*` covers
component-prefixed release tags in multi-package repositories (such as `<app>-v*` in
`BroTEK-Solutions/ha-addons` and `ui-v*` in monorepos using dotfile configs) alongside single-package
`v*` tags. Updating an existing `release-tags` tag ruleset preserves any extra include/exclude
patterns and rules as a floor. The `repos` key is optional and is validated
like the other `rulesets` keys: a unique list of `owner/repo` under a configured owner. Callers pin
`rknightion/.github` reusables to release SHAs, so a moved
tag is a supply-chain change. Immutable releases are the next step, enabled per repo only after its
release flow creates a draft, attaches assets, then publishes; a publish-then-upload flow breaks
under immutability.

## Actions

- Default `GITHUB_TOKEN` is read-only. "Allow GitHub Actions to create and approve pull requests"
  is on, so a workflow that asks for `pull-requests: write` can open a pull request with its own
  token (drift and enrichment bots open draft PRs this way). Approval grants nothing: the
  pull-request ruleset requires 0 approving reviews, so a bot approval cannot stand in for a
  person. A pull request opened with `GITHUB_TOKEN` does not start CI on its own.
- Every action must be pinned to a full commit SHA (`sha_pinning_required`). Reusable workflows are
  exempt by GitHub's design. **Enforcement reaches actions nested inside composite actions**
  (verified 2026-09-26: autopi-ha's Bandit job failed on python-bandit-scan's own `@v3`/`@main`
  refs), so the aligner checks nested refs too and switches pinning off on a repo where any ref,
  nested or not, is unpinned, reporting `actions-not-pinned`. An org that already enforces pinning
  (m7kni) overrides that; a new loose ref there breaks CI until the action is replaced.
- `$/path` (self-repository syntax) counts as the repo's own action: always allowed, always pinned.
- **Explicit allowlist** (`actions_allowlist`): GitHub-owned actions, the two `.github` hubs, and
  the named third-party actions the fleet actually uses. Adding an action means adding it here
  first. The aligner only applies the allowlist to a repo whose workflows are fully covered, and
  reports the uncovered `uses:` instead, so a new action is flagged rather than breaking CI.
  **The allowlist also gates actions called from inside a composite action** (trivy-action calls
  setup-trivy, setup-just calls setup-crate): each nested action needs its own pattern, or every
  job using the parent fails at "Set up job".
  `tj-actions/changed-files` is deliberately absent (compromised March 2025); ha-addons replaces
  it under HAB-0021.
- Use `repository_action_pins` for a specialised action needed by just one repository with its
  own Actions policy. Each entry names the exact repository and a list of action commits.
  Review a replacement SHA here before changing the caller. Remove the old pin once the caller
  has switched. Organisation policies still take precedence.
- Fork PRs from anyone outside the repo need approval before workflows run
  (`all_external_contributors`). The weaker first-time setting is bypassed by landing one typo fix.
- Private repos never run fork PR workflows.
- Cache: 10 GB, retention 14 days. **Never raise a repo above 10 GB.** 10 GB is the free allowance
  on every plan, public repos included. A 2026-09-26 test raising paperless-ngx-dedupe to 12 GB
  broke its buildx cache writes (`failed to reserve cache`) until reverted; the likely cause is that
  usage above 10 GB is paid, and with no budget the cache goes read-only. Longer
  retention costs nothing and keeps weekly-cadence repos warm. Artifacts and logs: 90 days. From
  2026-10-01 that window also governs workflow runs, checks and statuses.
- Every run also deletes caches that can never be restored: those scoped to a closed PR, and those
  scoped to a tag older than 24 hours. GitHub never cleans these itself.
- OIDC subject claims are **never written**. Repos created before 2026-07-15 emit the classic
  `sub` and later ones the immutable form; OpenBao, Tailscale and AWS trust policies are bound to
  whichever each repo emits.

## Security

Public repos (all free): secret scanning and push protection on; non-provider patterns requested but
**not available here**: GitHub returns 200 to the PATCH and leaves it disabled (verified 2026-09-26), so
the aligner reads it back and reports `security-unavailable`. A later full run finds that finding in
`findings-seen.json` and reports it again without sending the PATCH (each no-op write could fail the run);
delete its line there to make the next run try once more. Dependabot
alerts on (Renovate's `vulnerabilityAlerts` reads them); Dependabot security updates off (Renovate
raises the PRs); private vulnerability reporting on. Validity checks need a paid licence and stay
off. Code scanning is the `codeql.yml` reusable, so default setup stays off.

m7kni private repos: no GHAS spend. The org code security configuration `brewmdm-org-config-1`
turns on the free dependency graph and Dependabot alerts only.

## Org level

m7kni, BroTEK-Solutions and trustheader carry the same Actions policy at org level (allowlist, SHA pinning,
read-only token, fork approval), so a new repo starts compliant. m7kni's org cache retention cap is
raised to 14 days, because an org cap below the repo value silently limits it. m7kni's org
artifact and log retention is **7 days**: its private repos share one artifact-storage allowance,
and Portina's Playwright uploads exhausted it on 2026-10-10. The org value caps every repo (a repo
PUT above it is a 409), so m7kni repos are clamped to 7 rather than the profile's 90. BroTEK and
trustheader are on the Free plan: no org rulesets and no org cache settings.

## Not automatable

- "Auto-close issues with merged linked pull requests": UI only, no REST or GraphQL field.
- Per-user open PR cap on public repos: GitHub exposes only the bypass list over the API, not the
  cap itself. Set it in the UI.

## Output

One JSON object on stdout: `changes` (what was changed, or would be under `--dry-run`),
`findings` (things for a human: `needs-aggregator`, `actions-not-allowlisted`, `actions-not-pinned`,
`org-actions-held`, `tracker-bypass`, `tracker-bypass-allow-conflict`, `tracker-bypass-allow-unreached`,
`tracker-history-ruleset`, `ruleset-pr-held`, `label-archived`, `label-deletion-held`,
`label-migration-held`, `kept`),
`new_findings` (findings absent from the previous full, non-dry run;
state in `--state-dir`),
`cache_reclaimed` and `errors`. Exit 0 on a completed run, 2 if any API call failed.
