# Build the Workshop release for Apple silicon

Use a trusted PStack Builds checkout on macOS 27.3.1 with native Python 3.14.7,
Node 26.13.1, npm 11.20.0, Git, curl, and `sandbox-exec`.
Keep production credentials off the builder.
Run the commands from the root of a full PStack Builds clone at the reviewed commit.
The builder checks out that clone's HEAD in a temporary directory.
It ignores uncommitted application changes.

## Rebuild from the source asset

Download `workshop-source-f1929ced.tar.gz` from a published
`workshop-macos-arm64-` release that carries it. Set `source` to the downloaded file path.
Choose a new output directory under an existing parent.

```sh
output="$PWD/workshop-release"
python3 -I tools/workshop-release "$PWD" "$output" --source "$source"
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
Use a fresh `output` path.

```sh
python3 -I tools/workshop-release "$PWD" "$output" --inputs "$inputs"
```

## Build a new editor version

After the source, npm and patch pins in `tools/rebuild_workshop.py` change, the pins in
`tools/workshop-release` no longer match. Collect new inputs online, then build a candidate.
Commit the new recipe pins first, because the builder uses HEAD.

```sh
work=$(mktemp -d)
python3 -B tools/rebuild_workshop.py collect "$work/inputs"
python3 -I tools/workshop-release "$PWD" "$work/candidate" --inputs "$work/inputs" --candidate
python3 -I tools/workshop-release "$PWD" "$work/again" --inputs "$work/inputs" --candidate
cmp "$work/candidate/candidate.json" "$work/again/candidate.json" && cat "$work/candidate/candidate.json"
```

`--candidate` skips the store and archive pins and writes `candidate.json` with a `candidate-` tag. Never publish
a candidate. Copy the new source bundle name and both asset digests into `tools/workshop-release`,
`tests/test_workshop_release.py`, and this guide. Copy `store_sha256` into `tools/workshop-release`. Keep `$work/inputs` and the
source bundle. Another collection can produce a different pnpm index and different digests.
Commit the new pins, so `release.json` names the commit that holds them.
Then run [Build from local inputs](#build-from-local-inputs), which checks the new pins.
Follow the [Linux steps](WORKSHOP-LINUX-RELEASE.md#build-a-new-editor-version) for the other targets.

## Verify and distribute

Stop on a nonzero exit or a missing file. The builder leaves existing destinations intact.
Check the tag, source revision, asset sizes, and SHA-256 values in `$output/release.json`.
Compare `builds` with `git rev-parse HEAD`. The tag starts with `workshop-macos-arm64-`
and ends with the first nine characters of that commit. The `revision` field identifies the upstream editor.
Reject any digest mismatch or missing checksum output.

```sh
shasum -a 256 "$output"/*.tar.gz
```

- `pstack-workshop-darwin-arm64.tar.gz` must match `08b831dcc9fe43e9ec04e4c43215e96b293a41805d95e8d2cab04d021ca9547c`.
  Keep the runtime intact with its licenses, notices, and editor build record.
  The included README describes the standalone private pilot sample.
- `workshop-source-f1929ced.tar.gz` must match `a7655edcfa229075e672ffd19571f47054c66646a9037970832e6f8f6cad1114`.
  Retain this builder input separately from the runtime. It contains the original
  source archive, its MIT license, and the pinned pnpm index.

Stage both archives and `release.json` in a draft release on `mdsmithaustin/pstack-builds`
under the tag in `release.json`. Check the downloaded assets against the same digests.
Test open, edit, save, and reopen with the runtime on a clean Mac.
Keep the previous pilot for rollback. Obtain maintainer approval before production signing
or publication. Distribute only the runtime to Workshop users.
