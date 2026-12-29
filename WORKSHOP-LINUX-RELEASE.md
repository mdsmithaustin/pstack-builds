# Build the Workshop release for Ubuntu x86-64

Use a trusted PStack Builds checkout, bash, and Docker. Keep production credentials off the builder.
Run the commands from the root of a full PStack Builds clone at the reviewed commit.
The builder checks out that clone's HEAD in a temporary directory.
It ignores uncommitted application changes.

## Prepare the builder image

Build the Linux image from `tools/workshop/Dockerfile` and keep it as
[Retain the Linux build image](ENVIRONMENT.md) describes. The pinned digests come from
the retained image `sha256:f475497ffc13fcad5d6f5abe453c9b7616ed0f65ae29248b75d74d4b0d7cfe64`,
built from that Dockerfile. Ubuntu package versions can change when the Dockerfile is
built again, so a new image may produce different digests. Check the digests below
after any image change.

Set `image` to the retained image ID. Run each step as a
non-root user. Mount inputs read-only and give each step a new, empty output directory.

```bash
image=sha256:f475497ffc13fcad5d6f5abe453c9b7616ed0f65ae29248b75d74d4b0d7cfe64
docker_options=(--rm --platform linux/amd64 --pull=never --user "$(id -u):$(id -g)"
  -v "$PWD:/builds:ro")
```

## Rebuild from the source asset

Download `workshop-source-linux-x64-952b8086.tar.gz` from the PStack Builds release
`workshop-linux-x64-7166bb68b`. Set `asset_dir` to the directory that holds it.
Assembly needs networking disabled, so fetch and build in two steps.
The fetch step checks the source bundle and fetches the pinned pnpm, the locked
dependencies, and the runtime tarballs from npm. It skips the published Lavish package.
The retained pnpm index restores the exact store inventory.

```bash
asset_dir=/path/to/downloads
fetch_dir=$(mktemp -d)
release_dir=$(mktemp -d)
docker run "${docker_options[@]}" -v "$asset_dir:/asset:ro" -v "$fetch_dir:/out" "$image" \
  python3 -I /builds/tools/workshop-release /builds /out/inputs \
  --source /asset/workshop-source-linux-x64-952b8086.tar.gz --fetch
docker run "${docker_options[@]}" --network none -v "$fetch_dir/inputs:/inputs:ro" -v "$release_dir:/out" "$image" \
  python3 -I /builds/tools/workshop-release /builds /out/release --inputs /inputs
```

The second step rebuilds the source bundle and checks it against the pin.
The recipe checks the inventory, applies the PStack patch, runs the editor tests,
and packages the runtime.

## Build from local inputs

For the first release, set `inputs` to a directory with `source/` and `reference/`.
Keep `source/source.tgz`, `source/pnpm-11.1.1.tgz`, `source/store.json`, and `source/store/`
from the original Linux staging. Keep the digest-named runtime tarballs under `reference/`.
Exclude the published editor.

```bash
inputs=/path/to/inputs
release_dir=$(mktemp -d)
docker run "${docker_options[@]}" --network none -v "$inputs:/inputs:ro" -v "$release_dir:/out" "$image" \
  python3 -I /builds/tools/workshop-release /builds /out/release --inputs /inputs
```

## Verify and distribute

Stop on a nonzero exit or a missing file. The builder leaves existing destinations intact.
Check the tag, source revision, asset sizes, and SHA-256 values in `$release_dir/release/release.json`.
Compare `builds` with `git rev-parse HEAD`. The tag starts with `workshop-linux-x64-`
and ends with the first nine characters of that commit. The `revision` field identifies the upstream editor.
Reject any digest mismatch or missing checksum output.

```bash
shasum -a 256 "$release_dir"/release/*.tar.gz
```

- `pstack-workshop-linux-x64.tar.gz` must match `57c31e6db4518968f6afdafa410b786e8ce4b6379524dd96c4efa2074e99ba6d`.
  Keep the runtime intact with its licenses, notices, and editor build record.
  The included README describes the standalone pilot sample on Ubuntu.
  The build record keeps the Ubuntu release and toolchain and leaves out the builder kernel.
- `workshop-source-linux-x64-952b8086.tar.gz` must match `078a2da07bc02f659d235348be00dfb50a24abb8ce2906949ce051366b5f480a`.
  Retain this builder input separately from the runtime. It contains the original
  source archive, its MIT license, and the pinned Linux pnpm index.

Stage both archives and `release.json` in a draft release on `mdsmithaustin/pstack-builds`
under the tag in `release.json`. Check the downloaded assets against the same digests.
Test open, edit, save, and reopen with the runtime on a clean Ubuntu host.
Obtain maintainer approval before publication. Distribute only the runtime to Workshop users.
