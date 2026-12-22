# docs-check: page kinds, links and settings pages

`.github/actions/docs-check` checks a repository's `docs/` on a pull request, before the docs site
builds it. The writing rules it enforces are in the [style guide](../../vended/docs-style.md). The
tests are `tests/test_docs_check.py`.

## Adopt it

Add one step to a job that checks out the repository and that `ci-success` needs. The job must also
run on a documentation-only pull request, so do not gate it on the `app` output of
[`changes`](../changes/README.md).

```yaml
      - name: Check the docs
        uses: rknightion/.github/.github/actions/docs-check@<release-sha> # vX.Y.Z
```

While pages still lack their front matter, add `page-kinds: warn`. Remove it when they are done:

```yaml
        with:
          page-kinds: warn
```

With a hand-written settings page, name the page and a command that prints the settings:

```yaml
        with:
          settings-command: go run ./internal/config/listsettings
          settings-pages: configuration.md
```

The step installs what it needs, uv included, under the runner's temporary directory. It changes
nothing in the job's own environment and works on Linux and macOS runners. To run the check on your machine, from the repository root:

```sh
uv run https://raw.githubusercontent.com/rknightion/.github/<release-sha>/.github/actions/docs-check/docs_check.py
```

## Inputs

| Input | Default | Meaning |
| --- | --- | --- |
| `page-kinds` | `fail` | `warn` reports the page kind rules without failing. Links and settings always fail. |
| `settings-command` | empty | Runs in `bash` at the repository root with the job's environment and prints one setting name a line. No output, or a failure, fails the check. |
| `settings-pages` | empty | Pages under `docs/`, separated by spaces or new lines. Goes with `settings-command`. |
| `settings-column` | `Setting` | First column heading of the tables that list settings. Case does not matter. |

A pull request can change what `settings-command` runs, so use the step in a job with a read-only
token and no secrets.

## What it checks

- **Page kinds.** Every page has an allowed `kind` and `reader`. A design page also has
  `reader: contributor`, a `design_status`, and a link to a page that is not a design page before its
  first `##` section. In `docs.toml`, design pages sit in a "Design records" group, last in the menu.
  Pages named `index.md`, `README.md`, `changelog.md` and `404.md` are exempt.
- **Links.** Each relative link reaches a file, and each `#anchor` a heading or another id. A link
  out of `docs/` fails, because it is dead on the site. A repository with no `docs.toml` has no
  site, so there a link may reach any file in the repository. A menu entry in `docs.toml` needs its page. Links to other sites are not
  followed, and nor are absolute addresses in raw HTML.
- **Settings.** The names in backticks in the first column of the settings tables match the command's
  output exactly, in both directions. A table about something else needs a different first heading.

Files the site does not publish are not checked: `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, snippets under
`includes/`, and anything in `[site] exclude` of `docs.toml`.

## How it reads a page

A real Markdown parser decides what is a link, code, a heading or a table, never a pattern. With a
`docs.toml`, that is Python-Markdown with the docs sites' extensions, including files a page pulls in,
such as the changelog. Without one, it is `markdown-it-py`, which reads a page as GitHub does. The
rendered page has no line numbers, so a message's line is found by searching the source for the
address: it can name an earlier line that holds the same text.

`SITE_EXTENSIONS` in `docs_check.py` must match the docs hub's shared configuration. When the hub adds
an extension, add it here. The parsers are pinned in the script and, with hashes, in
`docs_check.py.lock`. After changing a version, run:

```sh
uv lock --script .github/actions/docs-check/docs_check.py
```
