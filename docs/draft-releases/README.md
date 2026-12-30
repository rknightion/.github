# Publish a complete release

By default `auto-rc` pushes the tag, publishes the GitHub prerelease and returns
`tag`. Only then does the caller publish images, charts and binaries. A failed
publisher can therefore leave a public prerelease with missing artefacts.

To opt in, set `draft: true` on the `auto-rc` call. The tag is still public so
publishers can check it out. The prerelease stays a draft. Configure every
publisher to leave it that way, then add a final job like this to the caller.
Replace `HUB_SHA` with the same full commit used for the other hub workflows.

```yaml
  finalise:
    needs: [rc, publish, binaries]
    if: needs.rc.outputs.tag != ''
    permissions:
      contents: write
    uses: rknightion/.github/.github/workflows/finalise-release.yml@HUB_SHA
    with:
      release-tag: ${{ needs.rc.outputs.tag }}
      publisher-results: ${{ needs.publish.result }},${{ needs.binaries.result }}
      registry-paths: |
        ghcr.io/${{ github.repository }}
```

Include every required publisher in both `needs` and `publisher-results`.
Do not allow errors on them. List only registry paths the jobs publish with
the version tag without its leading `v`. Put paths whose tag keeps the `v`
(`vX.Y.Z`) in `prefixed-registry-paths` instead. Omit both for files only.
The last job adds those references and the names of uploaded GitHub assets to
the notes and publishes in one update. It refuses an empty list.

A failed, skipped or cancelled publisher leaves the draft private. The tag and
any successful registry pushes remain visible. They are not proof of a complete
release. Inspect the failed job and rerun failed jobs against the same draft
before publication. Do not rerun uploads against a published release.

## Stable releases and immutable assets

Change both flows together if they share GoReleaser. In the caller's
`release-please-config.json` set `draft` and `force-tag-creation` to true.
Release Please creates the Git ref before the draft. Without the second option
GitHub can defer the tag until publication and break publisher checkouts.
The caller still gates publishers on `release_created`. Use the final job above
with the release job in place of `rc`, and its `tag_name` output in place of
`tag`. Leave unrelated edge builds out of `needs`.

For both flows pass `require-draft: true` to `container-publish` and `binaries`.
For binaries use one standard GoReleaser config with the following settings:

```yaml
release:
  draft: true
  use_existing_draft: true
  prerelease: auto
```

GoReleaser matches the draft by title. Keep its default title and set
`include-component-in-tag: false` and `include-v-in-release-name: true` in
Release Please for a single package with a `v` tag. Do not override the config
on the command line. The binary job checks the title and config before running
GoReleaser. The upload steps check draft status before attaching files.
Callers that omit the inputs retain their existing publication order.

Verify the tag, notes, assets and registry versions on a full pilot release
before enabling immutable releases there. Then verify another complete release.
No publisher should need to replace files after the final job.
