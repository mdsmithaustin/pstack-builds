# Build the Workshop release for Ubuntu x86-64 or ARM64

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

## Build a new editor version

Read [the Mac steps](WORKSHOP-RELEASE.md#build-a-new-editor-version) for when this applies and which files to update.
Set `image` and `docker_options` for one platform, then run the online collection and two offline builds.

```bash
work=$(mktemp -d)
docker run "${docker_options[@]}" -v "$work:/out" "$image" \
  python3 -B /builds/tools/rebuild_workshop.py collect /out/inputs
for name in candidate again; do
  docker run "${docker_options[@]}" --network none -v "$work:/out" -v "$work/inputs:/inputs:ro" "$image" \
    python3 -I /builds/tools/workshop-release /builds "/out/$name" --inputs /inputs --candidate
done
cmp "$work/candidate/candidate.json" "$work/again/candidate.json" && cat "$work/candidate/candidate.json"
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

- `pstack-workshop-linux-x64.tar.gz` must match `92e323def135d36e77cabe17061fb63a6932de265a0a73be0a11475a79c9ac47`.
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

## Build for Ubuntu ARM64

Use an ARM64 host whose Docker runs linux/arm64 natively. Build the image once with
`docker build --platform linux/arm64 --provenance=false --load -q - < tools/workshop/Dockerfile.arm64`.
That definition differs from `tools/workshop/Dockerfile` only in the Node tarball. The ARM64 digests
come from the retained image `sha256:2c34a378f5105e7cd2211024c2c83efbe1d58f7f2750e2a2f9c6b041f8ff20fd`.
Check the digests below after any image change.

```bash
image=sha256:2c34a378f5105e7cd2211024c2c83efbe1d58f7f2750e2a2f9c6b041f8ff20fd
docker_options=(--rm --platform linux/arm64 --pull=never --user "$(id -u):$(id -g)"
  -v "$PWD:/builds:ro")
```

`tools/environment` retains only the AMD64 image. Save this one with
`docker save -o linux-arm64-image.tar "$image"` and keep the archive's SHA-256 with it.
Use the same Docker image store type for saving and loading so image IDs match.
To restore, check that SHA-256 and run `docker load -i linux-arm64-image.tar`.
Stop unless `docker image inspect --format '{{.Id}}' "$image"` prints the ID above.

Follow the steps above with these values. Use `workshop-source-linux-arm64-952b8086.tar.gz` from the
published `workshop-linux-arm64-` release as the source asset. The tag in `release.json` starts with
`workshop-linux-arm64-`. The pnpm index differs by platform, so the x64 source asset cannot build ARM64.

- `pstack-workshop-linux-arm64.tar.gz` must match `749ddef0f5ae9b11940401b11d8c337661da6c0b0661e2bbeb5baa3ec95c2c65`.
  Its README names Ubuntu 24.04 ARM64, and its build record names `linux` and `arm64`.
- `workshop-source-linux-arm64-952b8086.tar.gz` must match `bb6ee48d7ed1eae1f0635cf2ffa4b49365243f45a400d73c98fa19944c458450`.
  It holds the same source archive as the x64 asset and the ARM64 pnpm index.

For the first ARM64 release, collect the staging on the ARM64 image with networking enabled.

```bash
staging_dir=$(mktemp -d)
docker run "${docker_options[@]}" -v "$staging_dir:/out" "$image" \
  python3 -I /builds/tools/rebuild_workshop.py collect /out/staging
```

Stop unless it prints source store inventory SHA-256
`29d08ae4c6ffda98ab9c5743671e6fc99acfafa9643205de49fab47d629b8d61`. Build the inputs directory as
[Build from local inputs](#build-from-local-inputs) describes. Copy `source/` whole. Copy to
`reference/` only the tarballs that `workshop/app/package-lock.json` locks, without the published editor.
Test open, edit, save, and reopen with the runtime on a clean Ubuntu ARM64 host.
