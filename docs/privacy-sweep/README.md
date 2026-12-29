# Privacy sweep

The privacy sweep reports email addresses, public IPv4 addresses, credential shapes and other
identifiers in the lines a change adds, so they never reach a repository's history. It runs in two
places from one script:

- in CI, through the reusable workflow `.github/workflows/privacy-sweep.yml`, on every pull request;
- locally, from the copy the vend sync places at `.github/privacy/sweep` in each enrolled repository.

The script is `vended/privacy/sweep` (Python 3.15 or newer, standard library only). Its default
patterns are `vended/privacy/identifier-patterns.txt`, and its tests are `scripts/privacy/test_sweep.py`.

## Caller

Create a caller workflow in the calling repository from this example and pin it:

```yaml
name: privacy-sweep

on:
  pull_request:

permissions: {}

jobs:
  privacy-sweep:
    permissions:
      contents: read
    uses: rknightion/.github/.github/workflows/privacy-sweep.yml@<release SHA> # vX.Y.Z
    # with:
    #   runs-on: ubuntu-latest      # GitHub-hosted or self-hosted
    #   strict-addresses: false     # true also reports RFC 1918, link-local and CGNAT addresses
```

Trigger it on `pull_request` only. Any other event fails the job on purpose, because a skipped required
check reports success. The job uses no secrets, so it runs the same on a pull request from a fork.
The workflow sets up Python 3.15 with `actions/setup-python` and fails closed below 3.15.

The called job is named `Privacy sweep`, so with the caller above the check run is
`privacy-sweep / Privacy sweep`. Require that full name in the branch ruleset.

### Before distributing the Python 3.15 floor

The `privacy-sweep.yml` and `pr-metadata.yml` reusables provision and check Python 3.15 before
running their hub copy. Check that your pin includes those steps. A job that calls its checkout's
`.github/privacy/sweep` directly must set up Python 3.15 in that job first. Invoke the sweep with
the interpreter selected by that setup and propagate a non-zero result. Do not depend on the
runner image's default `python3`.

For pre-push hooks, provision a trusted Python 3.15 on each host and use its absolute path. Update
both the hook installer and already installed hooks. A missing interpreter must block the push,
not skip the sweep or fall back to an older interpreter. Test the installed hook with the PATH Git
actually gives it, not just from an interactive shell. See the
[shared Python standard](../python-standard.md#run-scripts-with-the-right-interpreter) for hook
interpreter selection. Check the selected version in both paths before invoking the sweep: the old
copy still accepts Python 3.12 to 3.14.

Land and verify those prerequisites before merging the floor change: a push to hub `main` that
changes the vended script triggers `vend-sync`. For each receiving caller, check that clean input
passes, a seeded finding blocks, and an old or missing interpreter blocks. Review that the sync
dry run lists only `.github/privacy/sweep` and its `.vended.json` record. In agent-history, update
the exact-byte assertion in the same pull request as the copied script. Require green checks on
every sync pull request.

### Inputs

| Input | Default | Meaning |
| --- | --- | --- |
| `runs-on` | `ubuntu-latest` | Runner label. |
| `harden` | `false` | Deprecated, no effect: harden-runner is no longer run. Still accepted so callers that pass it keep starting. |
| `strict-addresses` | `false` | Also report private addresses (RFC 1918, link-local, CGNAT). |

## What binds the sweep

The sweep is not read from the caller's repository. The reusable workflow checks out
`rknightion/.github` at `job.workflow_sha`, the commit the caller named in `uses:`, and runs the script
and default patterns from there. The caller's `.github/privacy/patterns.txt`,
`.github/privacy/allow.txt` and `.github/privacy/exempt.txt` are read from the pull request's base commit,
so a pull request cannot loosen its own sweep by editing them. The head commit supplies only the diff, and nothing from it runs.

The limit: on a `pull_request` event the caller workflow file comes from the pull request head, so a pull
request can repoint `uses:`, change the inputs or replace the job with a stub of the same name. This is
the same limit `docs/ac-evidence/README.md` describes. Review any pull request that changes
`.github/workflows` or `.github/actions`.

## Rules

Every added line is checked against:

- **pattern**: each line of the default patterns file, of the repository's `.github/privacy/patterns.txt`
  when present, and of every `--patterns FILE`. The finding names the file and line, for example
  `pattern:identifier-patterns.txt:23`.
- **email**: an email address. Allowed: `example.com`, `example.org`, `example.net` and their subdomains,
  any host under `.example`, a host under the reserved names `.test`, `.invalid` and `.localhost` (RFC 2606, RFC 6761) when the
  host clearly ends there, GitHub noreply
  addresses, and image asset names such as `icon@2x.png`.
- **address**: a public IPv4 address. Always allowed: `0.0.0.0/8`, loopback, the RFC 5737 documentation
  ranges (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`), `192.0.0.0/24`, `198.18.0.0/15`, and
  multicast and reserved space. Allowed unless `--strict-addresses`: RFC 1918 ranges, link-local
  `169.254.0.0/16` and CGNAT `100.64.0.0/10`, because many repositories document a LAN device's default
  address.

A dotted quad that reads as a version is not an address: one inside a longer dotted number
(`1.2.3.4.5`), one directly after a letter or digit (`v1.2.3.4`), one directly after a version operator
(`==`, `>=`, `<=`, `~=`, `!=`, `^`, `~`), or one after the word `version`, `ver`, `release` or `build`.

Content that starts with the gzip magic bytes is decompressed (every member, at most 256 MiB) and swept with decompressed
line numbers. In a diff sweep a gzip file that gains any line is swept whole. Its header bytes
(file name, comment, extra) are swept with line 1. Gzip that cannot be read, or that is over a cap (256 MiB, 1,000,000 lines,
1000 members), exits 2. Gzip inside gzip is not opened, and a change that only deletes rows adds nothing to sweep, so gzip
uncovered by one is not seen.

Content that starts with the PNG signature is parsed strictly by chunk: valid `IDAT` zlib image streams
matching `IHDR` dimensions and scanline filter bytes (`0`-`4`) are validated incrementally (up to 256 MiB)
and skipped, while `tEXt`, `zTXt` (inflated with a 64 MiB cap), `iTXt` (inflated when compressed), all other
chunks and any trailing bytes after `IEND` are swept. Malformed PNGs (including invalid, truncated, or
over-length `IDAT` streams, invalid scanline filter bytes, and trailing bytes inside `IDAT` after zlib EOF)
fail closed by falling back to raw byte sweeping (retaining any compressed text already inflated from valid
chunks); unreadable or over-cap compressed PNG text or oversized `IDAT` pixel streams exit 2. In a diff sweep
a PNG file that gains any line is swept whole.

The default patterns cover credential shapes (GitHub, GitLab, AWS, Google, Slack, Stripe, npm, PyPI,
Tailscale and model provider tokens, JSON web tokens, PEM private key headers, passwords in URLs) and
consumer mailbox domains.

### Per-repository files

The vend sync never writes these three files; the repository owns them.

- `.github/privacy/patterns.txt` adds patterns. One case-insensitive regular expression per line; a line
  starting with `#` and an empty line are comments. Only the portable subset is accepted: literal
  letters, digits and `@ _ : = % ~ ! & , / -`, an escaped dot `\.`, a bracket set of plain characters or
  ranges, and one `+ * ?` or `{n,m}` after an atom. No wildcard dot, alternation, anchors, groups or
  class shorthands; add a line instead of an alternation. Bracket one letter (`hos[t]-[0-9]+`) so the
  pattern does not match its own line. A line outside the subset stops the sweep with exit 2. The same
  syntax feeds a tracker identifier sweep, so one file can serve both.
- `.github/privacy/allow.txt` lists literal strings, one per line, that are never findings, for example
  a vendor's documented default address. A finding is suppressed when its matched text lies inside one
  occurrence of one allowed string on the same line, with ASCII letters compared without regard to case
  and every other character exactly. Two entries never combine to cover a finding. Lines starting with
  `#` in column 1 are comments. A line holding a control or separator character (tab, vertical tab, form
  feed, U+2028 and the like) or a `#` after leading whitespace stops the sweep with exit 2, because it
  could carry an entry the reader does not see.

Because CI reads `allow.txt` from the base commit, the pull request that adds an entry still reports
the string it allows. Land the allow entry on its own first, or have a maintainer accept that one
failing run.

- `.github/privacy/exempt.txt` switches named rule classes off for one vendored public file that the
  repository cannot edit, for example an upstream API specification whose examples hold addresses. It is
  not for the repository's own text: write the shape there instead. One entry per line,
  `CLASS[,CLASS] PATH`, with single spaces as shown:

  ```
  # Upstream public specification, vendored unchanged.
  email,address,public-pem spec/openapi.json.gz
  ```

  | Class | No longer reported in that file |
  | --- | --- |
  | `email` | The email address rule. |
  | `address` | The public IPv4 address rule. |
  | `public-pem` | The pattern finding on a PEM header that names a `CERTIFICATE` or an `X509 CRL`. |

  Every other rule still applies to the file: token shapes, passwords in URLs, private key and other PEM
  headers, consumer mailbox domains and the repository's own patterns. The path is relative to the
  repository root and compared exactly, with no globs and no directories. A renamed or copied file is a
  different path. There is no class that switches off a whole file or all patterns. An unknown class, a
  path outside that form, a carriage return anywhere but before a newline or a path listed twice stops the sweep with exit 2, so a bad entry on the base
  branch fails every pull request until it is fixed.

  Exemptions apply to branch and staged sweeps, not to `--files`, and not to the finding on a file name.
  The sweep cannot tell whether the content under a public header is what the header says.

  In CI the entry is read from the base commit, so land it on its own first: it takes effect from the next
  pull request, and only once the caller pins a release of this repository that knows the file. An older
  pin ignores it.

## Local run

From the repository root, with Python 3.15 on your PATH:

```bash
python3.15 .github/privacy/sweep --staged            # the lines staged for the next commit
python3.15 .github/privacy/sweep                     # the lines this branch adds over the default base
python3.15 .github/privacy/sweep --base upstream/main
python3.15 .github/privacy/sweep --files docs/       # whole files; a directory is walked
python3.15 .github/privacy/sweep --self-test
```

In this repository the script is `vended/privacy/sweep`.

Options: `--patterns FILE` (repeatable), `--allow FILE` (in place of `.github/privacy/allow.txt`),
`--exempt FILE` (in place of `.github/privacy/exempt.txt`), `--strict-addresses`, `--head REF` (with a branch sweep) and `--no-repo-files` (ignore the repository's
`.github/privacy/` files, as CI does).

A branch sweep diffs from the merge base of the base and head, so changes that landed on the base branch
since the branch point are not counted. With no `--base`, the sweep picks `upstream/HEAD` when an
`upstream` remote exists, then the remote that `gh` recorded as the base repository, then `origin/HEAD`
when `gh` reports that origin is not a fork. Otherwise it refuses and prints the fix, usually
`git remote add upstream <parent URL> && git fetch upstream && git remote set-head upstream --auto`. It
prints the base it chose on stderr. It never assumes `origin` on a fork.

Diffs are read with `git diff --text --no-ext-diff --no-textconv`, so a NUL byte or a `-diff` or
`binary` attribute set by the same change cannot hide a line. A file whose content starts with a
UTF-16 or UTF-32 byte order mark is decoded and swept whole, and its raw bytes are swept as well in
the two NUL views below, because UTF-8 bytes behind a byte order mark can decode without error into
unrelated text. Content in which NUL bytes are a fifth
or more of the bytes (binary, or UTF-16 without a byte order mark) is swept twice: once with its
NUL bytes removed, so UTF-16 text matches, and once with each NUL read as a line break, so a NUL
still separates the bytes either side of it. A finding both views see is reported once. In a branch
or staged sweep, a file any of whose added lines holds a NUL byte is judged by its whole content at
the head: when that content needs decoding as above, the whole file is swept with file line
numbers. A branch or staged sweep also checks the path of every file the change adds, copies or
renames to.

## Output and exit codes

A finding prints `finding: path:line:column: rule` and never the matched text, because the output
lands in CI logs. A finding in a file name prints `finding: path:0:0: rule (file name)`; the path is
already public in the diff. The fixed prefix keeps a file named like a workflow command
(`::error::...`) from starting a line, and control characters in a path are escaped. The summary goes
to stderr.

| Exit | Meaning |
| --- | --- |
| 0 | Clean. |
| 1 | Findings. |
| 2 | Cannot sweep: Python older than 3.15, a missing or empty default patterns file, a pattern outside the portable subset, a malformed exempt entry, an unknown ref, an undecidable default base, a git failure or any crash. Nothing counts as clean. |
