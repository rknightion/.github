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
the version tag without its leading `v`. Omit `registry-paths` for files only.
The last job adds those references and the names of uploaded GitHub assets to
the notes and publishes in one update. It refuses an empty list.

A failed, skipped or cancelled publisher leaves the draft private. The tag and
any successful registry pushes remain visible. They are not proof of a complete
release. Inspect the failed job and rerun failed jobs against the same draft
before publication. Do not rerun uploads against a published release.
