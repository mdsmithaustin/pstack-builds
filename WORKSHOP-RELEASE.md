# Build the Workshop release for Apple silicon

Use a trusted PStack Builds checkout on macOS 27.3.1 with native Python 3.14.7,
Node 26.13.1, npm 11.20.0, Git, curl, and `sandbox-exec`.
Keep production credentials off the builder.
Set `pstack` to a local clone of [PStack](https://github.com/mdsmithaustin/pstack)
that contains commit `f031207a2280ec5307cad8cf7316e2abd5e35922` from PR 755.
The builder checks out that commit in a temporary clone.

## Rebuild from the source asset

Download `workshop-source-952b8086.tar.gz` from the PStack Builds release
`workshop-macos-arm64-f031207a2`. Set `source` to the downloaded file path.
Choose a new output directory under an existing parent.

```sh
output="$PWD/workshop-macos-arm64-f031207a2"
python3 -I tools/workshop-release "$pstack" "$output" --source "$source"
```

The builder checks the source bundle before reading its files.
It fetches the pinned pnpm and locked dependencies from npm.
It skips the published Lavish package.
The retained pnpm index restores the exact store inventory after a fresh fetch.
The recipe checks the inventory, applies the PStack patch, runs the editor tests,
and packages the runtime with networking disabled.

## Build from local inputs

For the first release or an offline rebuild, set `inputs` to the original Mac staging directory.
Keep `source/source.tgz`, `source/pnpm-11.1.1.tgz`, `source/store.json`, and `source/store/`.
Keep the digest-named runtime tarballs under `reference/`. Exclude the published editor.
Use the same `pstack` variable and a fresh `output` path.

```sh
python3 -I tools/workshop-release "$pstack" "$output" --inputs "$inputs"
```

## Verify and distribute

Stop on a nonzero exit or a missing file. The builder leaves existing destinations intact.
Check the tag, source revision, asset sizes, and SHA-256 values in `$output/release.json`.
Reject any digest mismatch or missing checksum output.

```sh
shasum -a 256 "$output"/*.tar.gz
```

- `pstack-workshop-darwin-arm64.tar.gz` must match `998d3ecdf765a96a827eea347281b393c8c961abcbbb672cb77b53c6d454bfc6`.
  Keep the runtime intact with its licenses, notices, and editor build record.
  The included README describes the standalone private pilot sample.
- `workshop-source-952b8086.tar.gz` must match `c744cfc803aa174103081d4c048d04fda92a8add3207517d5fcf78ff3ef9fab9`.
  Retain this builder input separately from the runtime. It contains the original
  source archive, its MIT license, and the pinned pnpm index.

Stage both archives and `release.json` in a draft release on `mdsmithaustin/pstack-builds`
under the tag in `release.json`. Check the downloaded assets against the same digests.
Test open, edit, save, and reopen with the runtime on a clean Mac.
Keep the previous pilot for rollback. Obtain maintainer approval before production signing
or publication. Distribute only the runtime to Workshop users.
