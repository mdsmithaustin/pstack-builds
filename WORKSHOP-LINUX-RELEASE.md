# Build the Workshop release for Ubuntu x86-64 or ARM64

Use a trusted PStack Builds checkout, bash, and Docker. Keep production credentials off the builder.
Run the commands from the root of a full PStack Builds clone at the reviewed commit.
The builder checks out that clone's HEAD in a temporary directory.
It ignores uncommitted application changes.

## Prepare the builder image

Load the retained image. The digests below come from these two images.

| Platform | Saved file | File SHA-256 | Image ID |
| --- | --- | --- | --- |
| linux/amd64 | `linux-image.tar` | `64fb256eb2353b71bca77ac1044f742c5a114b9b773cb6193cdcd6365a74ebba` | `sha256:b712d73fe089dfd65b542b9420d42feb889f1f90f3b9886a1b16edbf15e41c89` |
| linux/arm64 | `linux-arm64-image.tar` | `627e0ebfb74b5db7d4975d2caac4561e9639c2b57f5058e717afbb692f7d5502` | `sha256:0a12e07422f03a53059660ab66dceb663ddbba283443b1079c626ffe180fdae2` |

Set `media` to the directory that holds the saved file. Check the file's SHA-256, load it,
and stop unless every command succeeds and the loaded image has the listed ID.
Image IDs depend on Docker's image store type, so use the store type that saved the image.

```bash
image=sha256:b712d73fe089dfd65b542b9420d42feb889f1f90f3b9886a1b16edbf15e41c89
echo "64fb256eb2353b71bca77ac1044f742c5a114b9b773cb6193cdcd6365a74ebba  $media/linux-image.tar" | shasum -a 256 -c - &&
  docker load -i "$media/linux-image.tar" &&
  test "$(docker image inspect --format '{{.Id}}' "$image")" = "$image"
```

Run each step as a non-root user. Mount inputs read-only and give each step a new, empty output directory.

```bash
docker_options=(--rm --platform linux/amd64 --pull=never --user "$(id -u):$(id -g)"
  -v "$PWD:/builds:ro")
```

## Rebuild from the source asset

Download `workshop-source-linux-x64-f1929ced.tar.gz` from a published
`workshop-linux-x64-` release that carries it. Set `asset_dir` to the directory that holds it.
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
  --source /asset/workshop-source-linux-x64-f1929ced.tar.gz --fetch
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
mkdir "$work/builds"
for name in candidate again; do
  docker run "${docker_options[@]}" --network none -v "$work/builds:/out" -v "$work/inputs:/inputs:ro" "$image" \
    python3 -I /builds/tools/workshop-release /builds "/out/$name" --inputs /inputs --candidate
done
cmp "$work/builds/candidate/candidate.json" "$work/builds/again/candidate.json" && cat "$work/builds/candidate/candidate.json"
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

- `pstack-workshop-linux-x64.tar.gz` must match `72dc377577f99ce682fd6ebb022cee449e548e847e544f68903450081a6f7786`.
  Keep the runtime intact with its licenses, notices, and editor build record.
  The included README describes the standalone pilot sample on Ubuntu.
  The build record keeps the Ubuntu release and toolchain and leaves out the builder kernel.
- `workshop-source-linux-x64-f1929ced.tar.gz` must match `ca5b23bd9844e17d53701819240da68260b383f340684cb3930f3a63c3cad6f2`.
  Retain this builder input separately from the runtime. It contains the original
  source archive, its MIT license, and the pinned Linux pnpm index.

Stage both archives and `release.json` in a draft release on `mdsmithaustin/pstack-builds`
under the tag in `release.json`. Check the downloaded assets against the same digests.
Test open, edit, save, and reopen with the runtime on a clean Ubuntu host.
Obtain maintainer approval before publication. Distribute only the runtime to Workshop users.

## Build for Ubuntu ARM64

Use an ARM64 host whose Docker runs linux/arm64 natively. Load the retained ARM64 image
as [Prepare the builder image](#prepare-the-builder-image) describes.

```bash
image=sha256:0a12e07422f03a53059660ab66dceb663ddbba283443b1079c626ffe180fdae2
echo "627e0ebfb74b5db7d4975d2caac4561e9639c2b57f5058e717afbb692f7d5502  $media/linux-arm64-image.tar" | shasum -a 256 -c - &&
  docker load -i "$media/linux-arm64-image.tar" &&
  test "$(docker image inspect --format '{{.Id}}' "$image")" = "$image"
```

```bash
docker_options=(--rm --platform linux/arm64 --pull=never --user "$(id -u):$(id -g)"
  -v "$PWD:/builds:ro")
```

Follow the steps above with these values. Use `workshop-source-linux-arm64-f1929ced.tar.gz` from the
published `workshop-linux-arm64-` release as the source asset. The tag in `release.json` starts with
`workshop-linux-arm64-`. The pnpm index differs by platform, so the x64 source asset cannot build ARM64.

- `pstack-workshop-linux-arm64.tar.gz` must match `2843f7dbe6b7214a3d4b8bc3d06cfaa80fcec238cec2b55904ce93ef13f6368b`.
  Its README names Ubuntu 26.04 ARM64, and its build record names `linux` and `arm64`.
- `workshop-source-linux-arm64-f1929ced.tar.gz` must match `74a34e0bd253fb66195170c69ee153510b9efd0db2cc015eeaa4cc08b63430b8`.
  It holds the same source archive as the x64 asset and the ARM64 pnpm index.

Test open, edit, save, and reopen with the runtime on a clean Ubuntu ARM64 host.

## Replace the retained images

This section applies only when the maintainer decides to replace the retained images.
Ubuntu package versions can change when a Dockerfile is built again, so a new image may
produce different digests. Check every pinned digest again, then update the image table and
load commands above.

For AMD64, build and keep the image from `tools/workshop/Dockerfile` as
[Retain the Linux build image](ENVIRONMENT.md) describes.

For ARM64, build on a native ARM64 host. `tools/workshop/Dockerfile.arm64` differs from the
AMD64 definition only in the Node tarball. `tools/environment` retains only the AMD64 image,
so save this one yourself and record its ID and the file's SHA-256.

```bash
image=$(docker build --platform linux/arm64 --provenance=false --load -q - < tools/workshop/Dockerfile.arm64)
docker save -o linux-arm64-image.tar "$image"
```
