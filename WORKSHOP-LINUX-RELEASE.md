# Build the Workshop release for Ubuntu x86-64

Use a trusted PStack Builds checkout, bash, and Docker. Keep production credentials off the builder.
Set `pstack` to a local clone of [PStack](https://github.com/mdsmithaustin/pstack)
that contains commit `7166bb68beecfa5d56f39b899c5ba02e72d953a1`.
The builder checks out that commit in a temporary clone.

## Prepare the builder image

Set `image` to a local Ubuntu 24.04.5 LTS x86-64 image with these tools on `PATH`:

- the distribution `python3` (3.12), `git`, `curl`, `ca-certificates`, `tar`, and `gzip`
- Node 26.13.1 and npm 11.20.0 from the official `linux-x64` Node build

Any image with these contents works. The pinned digests record the Ubuntu release,
Node, and npm versions, so a different point release or toolchain changes the runtime digest.
The release was built in a private image with these contents, running as its non-root user.
Run the builder as a non-root user and mount only the directories each step names.

```bash
image=your-ubuntu-24.04-workshop-builder
docker_options=(--rm --platform linux/amd64 --pull=never --user "$(id -u):$(id -g)"
  -v "$pstack:/pstack:ro" -v "$PWD/tools:/builds/tools:ro")
```

## Rebuild from the source asset

Download `workshop-source-linux-x64-952b8086.tar.gz` from the PStack Builds release
`workshop-linux-x64-7166bb68b` into a new directory and set `work` to its path.
Assembly needs networking disabled, so fetch and build in two steps.
The fetch step checks the source bundle and fetches the pinned pnpm, the locked
dependencies, and the runtime tarballs from npm. It skips the published Lavish package.
The retained pnpm index restores the exact store inventory.

```bash
docker run "${docker_options[@]}" -v "$work:/out" "$image" \
  python3 -I /builds/tools/workshop-release /pstack /out/inputs \
  --source /out/workshop-source-linux-x64-952b8086.tar.gz --fetch
docker run "${docker_options[@]}" --network none -v "$work/inputs:/inputs:ro" -v "$work:/out" "$image" \
  python3 -I /builds/tools/workshop-release /pstack /out/release --inputs /inputs
```

The second step rebuilds the source bundle and checks it against the pin.
The recipe checks the inventory, applies the PStack patch, runs the editor tests,
and packages the runtime.

## Build from local inputs

For the first release, set `inputs` to a directory with `source/` and `reference/`.
Keep `source/source.tgz`, `source/pnpm-11.1.1.tgz`, `source/store.json`, and `source/store/`
from the original Linux staging. Keep the digest-named runtime tarballs under `reference/`.
Exclude the published editor. Run the second command above with `inputs` mounted at `/inputs`.

## Verify and distribute

Stop on a nonzero exit or a missing file. The builder leaves existing destinations intact.
Check the tag, source revision, asset sizes, and SHA-256 values in `release/release.json`.
Reject any digest mismatch or missing checksum output.

```bash
shasum -a 256 "$work"/release/*.tar.gz
```

- `pstack-workshop-linux-x64.tar.gz` must match `6a6b8899a7934cdbe0993592f4de3269583d7b036a6808f9670a70dd59fafdd5`.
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
