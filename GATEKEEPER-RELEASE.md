# Build the Gatekeeper release

One builder produces the Gatekeeper release for the machine it runs on.

| Machine | Go 1.25.0 | cgo | Release tag | Build key |
| --- | --- | --- | --- | --- |
| Apple silicon Mac | darwin/arm64 | on | `gatekeeper-macos-arm64-f640bc52f` | `f7a0022e15820ca6aa090d15` |
| Linux x86-64 | linux/amd64 | off | `gatekeeper-v0.1.0-linux-amd64` | `4f75e91a893e1cd2e907b240` |

Use a trusted PStack Builds checkout with native Python 3.14 or later, Git, and the Go toolchain
in the table first on `PATH`. The Mac build also needs the Xcode command line tools.
Keep production credentials off the builder.

The builder needs no PStack checkout. It owns the Gatekeeper patch in
[`tools/gatekeeper/anyharness.patch`](tools/gatekeeper/anyharness.patch), copied unchanged from PStack commit
`f640bc52f3cbae02c189fe15e5dcdd5757a66551` with its Go tests. The upstream MIT license sits beside it.
For `0.1.0`, the Mac tag and the `pstack` field in its `release.json` name that commit.
The Linux tag is a Gatekeeper version. It does not change when PStack skills change.

## Rebuild from the source asset

Download `no-mistakes-91d52d7b.tar.gz` from the PStack Builds release
`gatekeeper-macos-arm64-f640bc52f`. Set `source` to the downloaded file path.
Choose a new output directory under an existing parent.

```sh
output="$PWD/gatekeeper-release"
python3 -I tools/gatekeeper-release "$output" --source "$source"
```

The builder checks the source digest before unpacking it.
Go fetches the locked modules from `proxy.golang.org` only and checks them against `go.sum`.
It never downloads NoMistakes and disables the checksum database and version control fetches.
The builder checks the patch against `PATCH_SHA256` in `tools/gatekeeper-release` before applying it.
It runs the `TestPstack` tests in eight packages
and builds the binary in a disposable home, cache, and Go module cache.
It stamps the build key from the table into the binary.

An earlier command line put a PStack checkout path before the output path.
The builder still accepts that argument and ignores it.

## Build offline from a local module proxy

Set `proxy` to a retained Go module proxy directory for the same source.
Use the same `source` variable and a fresh `output` path.

```sh
python3 -I tools/gatekeeper-release "$output" --source "$source" --proxy "$proxy"
```

Go then reads modules only from that directory.

## Build Linux in the retained image

Use the [retained Linux build image](ENVIRONMENT.md) and `go1.25.0.linux-amd64.tar.gz`, which must match
`2852af0cb20a13139b3448992e69b868e50ed0f8a1e5940ee1de9e19a123b613`.
After the offline check, set `image` to the `image` ID in the retained `receipt.json`.
Set `go` to the toolchain archive and `scratch` to a new empty directory.
Mount the checkout and the inputs read-only, and give the container no network and no Docker socket.

```sh
docker run --rm --platform linux/amd64 --network none --user "$(id -u):$(id -g)" \
  -v "$PWD":/producer:ro -v "$source":/inputs/no-mistakes-91d52d7b.tar.gz:ro \
  -v "$proxy":/inputs/proxy:ro -v "$go":/inputs/go1.25.0.linux-amd64.tar.gz:ro \
  -v "$scratch":/scratch "$image" sh -ec '
    echo "2852af0cb20a13139b3448992e69b868e50ed0f8a1e5940ee1de9e19a123b613  /inputs/go1.25.0.linux-amd64.tar.gz" | sha256sum -c -
    mkdir /tmp/tool
    bsdtar -xzf /inputs/go1.25.0.linux-amd64.tar.gz -C /tmp/tool
    PATH=/tmp/tool/go/bin:$PATH python3 -I /producer/tools/gatekeeper-release \
      /scratch/gatekeeper-v0.1.0-linux-amd64 --source /inputs/no-mistakes-91d52d7b.tar.gz --proxy /inputs/proxy'
```

For the checks below, set `output="$scratch/gatekeeper-v0.1.0-linux-amd64"`.

## Verify and distribute

Stop on a nonzero exit or a missing file. The builder leaves existing destinations intact.
It stops unless the binary and the notices match the digests below.
Check the tag, build key, asset sizes, and SHA-256 values in `$output/release.json`.
The Mac file also names the PStack revision.
Reject any digest mismatch or missing checksum output. On Linux you can use `sha256sum` in place of `shasum -a 256`.

```sh
shasum -a 256 "$output"/pstack-gatekeeper-* "$output"/no-mistakes-*
```

On the Mac:

- `pstack-gatekeeper-darwin-arm64` must match `0708c8dcab2b25ab116d14100867db6736a34fa8caedbacab190f1761a0a311c`.
- `pstack-gatekeeper-notices.txt` must match `7110e7768fa795707e6b731359d1835aad930ea9ffeb1d851efed75c61d5332c`.

On Linux:

- `pstack-gatekeeper-linux-amd64` must match `e9041610f8d23a351fc2618f2a7af078c9490bc40c5274caaffb17494dd5b5c9`.
  It is statically linked.
- `pstack-gatekeeper-notices.txt` must match `c217041ae6380b469597effe8d641b1d9149c698d6e00884fcc7d726345bbc8e`.

On both:

- The notices hold the NoMistakes MIT license, the Go license, and the license files
  at the root of every module linked into the binary. A root file counts when its name
  is `LICENSE`, `LICENCE`, `COPYING`, or `NOTICE` in any case, optionally with a prefix
  ending in `-` or `_`, as in `SQLITE-LICENSE`, or a suffix starting with `.` or `-`,
  as in `LICENSE.txt`. License files in module subdirectories are not collected.
- `no-mistakes-91d52d7b.tar.gz` must match `b7c7215c84ec4c57c25b4d660bc11a8808eacebd85b8268a505116203894611d`.
  Retain this builder input separately from the binary. It is the original
  upstream source archive with its MIT license.

Stage all three assets and `release.json` in a draft release on `mdsmithaustin/pstack-builds`
under the tag in `release.json`. Check the downloaded assets against the same digests.
Distribute the binary with its notices. Obtain maintainer approval before production signing
or publication.

## Assemble the versioned contract

The contract release `gatekeeper-v0.1.0` gives consumers both binaries, their notices, the source archive,
and the patch under one version. The assembler needs no PStack checkout or engine rebuild.

Keep the Mac and Linux assets in separate directories. Both releases use the filename
`pstack-gatekeeper-notices.txt`. Set `mac` and `linux` to the respective directories of verified
build outputs or downloaded release assets. Choose a new output directory under an existing parent.

```sh
contract="$PWD/gatekeeper-v0.1.0"
python3 -I tools/gatekeeper-contract "$contract" --darwin-arm64 "$mac" --linux-amd64 "$linux"
```

The command copies the source archive from the Mac release, the patch from this checkout,
and each binary with its `pstack-gatekeeper-notices.txt`, renamed to `<binary>-notices.txt`.
The assembler checks every staged asset, including the patch, against its SHA-256 digest in
`tools/gatekeeper-release`. A mismatch stops assembly. Existing destinations stay intact.

The assembler writes `gatekeeper.json` with schema 1, version `0.1.0`,
Go `1.25.0`, the upstream revision, and the name and SHA-256 of every asset.
Each target also records `key`, the build key stamped into its binary, and `source_key`,
the key that a PStack source build of the same source and patch produces on that platform.

Check the contract with the release test:

```sh
PSTACK_GATEKEEPER_MAC_RELEASE="$mac" PSTACK_GATEKEEPER_LINUX_RELEASE="$linux" \
  python3 -B -m unittest discover -s tests -p test_gatekeeper_contract.py -v
```

Require seven tests with `OK`, exit zero, and no skips. Stage the seven files in a draft prerelease under
`gatekeeper-v0.1.0` and keep the earlier tags. Obtain maintainer approval before publication.

## Run the release test

Set `PSTACK_GATEKEEPER_SOURCE` to the same path.
Add `PSTACK_GATEKEEPER_PROXY` to test the offline build.
Require a nonempty run with `OK`, exit zero, and no skips.

```sh
PSTACK_GATEKEEPER_SOURCE="$source" python3 -B -m unittest discover -s tests -p test_gatekeeper_engine.py -v
```

To check the earlier command line on the Mac, repeat the command with `-p test_gatekeeper_release.py`.
The test uses a placeholder checkout path when you omit `PSTACK_REPO`. Linux skips this Mac-only test.

## Prepare the next release

The next release keeps the same module proxy and Linux image. It builds with Go 1.27.5 and uses one of these NoMistakes
sources with its matching patch. The steps above for `0.1.0` and their digests stay unchanged.

| NoMistakes commit | Source archive | SHA-256 | Patch |
| --- | --- | --- | --- |
| `46f4b652f05f35fcda211901efefd08d7ad57e9b` | `no-mistakes-46f4b652.tar.gz` | `052c10aa01cfd4395bb5461944bdebed79c3c4d5de0c221890d81f6d88ea6a0b` | [`anyharness-0.2.1.patch`](tools/gatekeeper/anyharness-0.2.1.patch) for the next release, [`anyharness-46f4b652.patch`](tools/gatekeeper/anyharness-46f4b652.patch) published in `0.2.0` |
| `91d52d7b96068808cfc2f49c872b81957028a3fc` | `no-mistakes-91d52d7b.tar.gz` | `b7c7215c84ec4c57c25b4d660bc11a8808eacebd85b8268a505116203894611d` | [`anyharness.patch`](tools/gatekeeper/anyharness.patch), published in `0.1.0` and `0.1.1` |

Use the `46f4b652` source and the `0.2.1` patch for the next release. Never change a published patch.
Use `91d52d7b` to reproduce `0.1.1`. Until a release retains the new archive, download it from the upstream
repository and check its SHA-256:

```sh
source="$PWD/no-mistakes-46f4b652.tar.gz"
curl -fsSL -o "$source" https://codeload.github.com/kunchenguid/no-mistakes/tar.gz/46f4b652f05f35fcda211901efefd08d7ad57e9b
shasum -a 256 "$source"
```

The builder recognizes the source by its SHA-256 and refuses any other archive. It also refuses a patch
that inserts lines without context into the `46f4b652` source, because Git could insert them at the wrong places.

Both `46f4b652` patches add `pstack-custody HOME`. PStack calls it on a stopped gate before a switch.
It prints one JSON object with `schema`, `repository`, `main`, `origin_sha256`, and `held`. An empty `held` means
the gate owns no unfinished or unpublished work. A nonzero exit means unknown, and PStack must not switch.
The command writes nothing to the gate. It reads gates from `0.1.0` onward and refuses a database that a later version changed.
Change `schema` when the meaning of a field changes.

The `0.2.1` patch also refuses to approve a Test step without a reason when the approval would be reported as a Test exception.
Nothing is recorded and Test stays parked. The refusal covers `--yes`, `axi respond`, the terminal interface and resumed runs,
and it names the `axi respond` command that takes `--reason`.

To move to a later upstream commit, commit the `46f4b652` tree with the `0.2.1` patch and cherry-pick that commit onto the new one.
Write the new patch with `git diff --binary -U3`. The `TestPstack` tests must pass on the new commit. Add the commit and its archive digest to `SOURCES` in
`tools/gatekeeper-release`.

The builder picks Go from the version. `0.1.0` and `0.1.1` need Go 1.25.0, and every other version needs Go 1.27.5.

The Mac build key and every `source_key` leave Go out, so a machine that already prepared the published key
would keep the binary from Go 1.25.0. The builder refuses the published patch for a new version.

The next release has no pinned digests in the checkout, so the build runs twice: once to generate candidate metadata, then again to
reproduce the reviewed metadata on each platform.

The next release can add a Linux ARM64 target, built with cgo off on a Linux aarch64 machine.
The `0.1.0` release keeps its two targets, and the builder refuses linux/arm64 without `--patch`.

Set `source` to the source archive, `patch` to its patch, and `version` to the new version, such as `0.2.1`.
Use the `proxy` and `image` values from the steps above. Set `go` to `go1.27.5.linux-amd64.tar.gz`. Both sources lock the same Go modules.

### Check the cache keys

PStack caches each build under its `key`, or under its `source_key` when it builds from source. Reusing a key would
leave an older binary in place. Build `0.2.1` only from its own patch. Run this check before the
candidate builds, and again before the reviewed rebuilds whenever `patch` or `source` is set to a different file:

```sh
PSTACK_GATEKEEPER_PATCH="$patch" PSTACK_GATEKEEPER_SOURCE="$source" \
  python3 -B -m unittest discover -s tests -p test_gatekeeper_source.py -k cache_keys
```

It reads the patch and source that the build will use. It checks that the `0.1.0`, `0.1.1` and `0.2.0` keys still match the
published contracts, and that no `0.2.1` key matches them or an earlier `0.2.0` trial. Require `OK` from a nonempty run.

Anyone who prepared an earlier `0.2.0` trial should delete its folders from `~/.cache/pstack/no-mistakes`. An absolute
`XDG_CACHE_HOME` replaces `~/.cache`. The new keys never use those folders. The test lists their names in `TRIAL_KEYS`.

### Build the candidates

On the Mac, run the builder with `--patch` and `--version`:

```sh
python3 -I tools/gatekeeper-release "$PWD/mac-candidate" --source "$source" --proxy "$proxy" \
  --patch "$patch" --version "$version"
```

On Linux, set `scratch` to a new empty directory and run the builder in the retained image:

```sh
docker run --rm --platform linux/amd64 --network none --user "$(id -u):$(id -g)" \
  -v "$PWD":/producer:ro -v "$source":/inputs/no-mistakes.tar.gz:ro \
  -v "$proxy":/inputs/proxy:ro -v "$go":/inputs/go1.27.5.linux-amd64.tar.gz:ro \
  -v "$patch":/inputs/anyharness.patch:ro -v "$scratch":/scratch "$image" sh -ec '
    echo "174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91  /inputs/go1.27.5.linux-amd64.tar.gz" | sha256sum -c -
    mkdir /tmp/tool
    bsdtar -xzf /inputs/go1.27.5.linux-amd64.tar.gz -C /tmp/tool
    PATH=/tmp/tool/go/bin:$PATH python3 -I /producer/tools/gatekeeper-release /scratch/release \
      --source /inputs/no-mistakes.tar.gz --proxy /inputs/proxy --patch /inputs/anyharness.patch "$@"' \
  sh --version "$version"
```

The builder checks the source digest, applies the patch, runs the `TestPstack` tests, and stamps the build key.
It records the binary and notices digests in `release.json` for review.

- On Mac, the tag is `gatekeeper-v<version>-darwin-arm64`. The build key equals `source_key`.
  It depends on `Darwin arm64`, the source digest, and the patch. Changing only the version leaves the key unchanged.
- On Linux, the tag is `gatekeeper-v<version>-linux-amd64`.
  The build key includes the tag, Go version, `CGO_ENABLED=0`, source digest, and patch.
- On Linux ARM64, the tag is `gatekeeper-v<version>-linux-arm64`. The build key follows the Linux rule with this tag.
  Its `source_key` depends on `Linux aarch64`, the source digest, and the patch.

To add Linux ARM64, use a Linux aarch64 machine with native Python 3.14 or later, Git, and Go 1.27.5 for
linux/arm64 first on `PATH`. The retained image is linux/amd64 only. Check `go1.27.5.linux-arm64.tar.gz`
against the SHA-256 listed at <https://go.dev/dl/> before unpacking it.
Keep production credentials off the builder. Run the builder with the same `source` and `proxy`:

```sh
python3 -I tools/gatekeeper-release "$PWD/arm64-candidate" --source "$source" --proxy "$proxy" \
  --patch "$patch" --version "$version"
```

### Review the candidate metadata

Keep each `release.json` with its assets. Set `mac="$PWD/mac-candidate"` and `linux="$scratch/release"`.
Write the candidate contract.

```sh
python3 -I tools/gatekeeper-contract "$PWD/candidate" --darwin-arm64 "$mac" --linux-amd64 "$linux" \
  --patch "$patch" --version "$version"
```

To include Linux ARM64, set `arm64` to the Linux ARM64 output directory and add `--linux-arm64 "$arm64"`.
The assembler accepts `--linux-arm64` only with `--patch`.

The assembler checks each report against the expected tag, build key, Go version, and upstream revision.
It checks asset sizes and SHA-256 digests against the files in each directory, and checks each directory's
source archive against the pinned digest. Every directory must come from the same source.
A mismatch stops assembly. Review the version, patch digest, keys, and asset digests in `candidate/gatekeeper.json`.
Copy the file outside the output directory and set `reviewed` to the copy.

### Reproduce and assemble the reviewed release

Rebuild each platform in a fresh output directory, using `--contract "$reviewed"` in place of
`--version "$version"`. For Linux, use a new `scratch`, add `-v "$reviewed":/inputs/gatekeeper.json:ro`,
and end the command with `sh --contract /inputs/gatekeeper.json`.
For Linux ARM64, run the builder on the Linux aarch64 machine in a fresh output directory.
The builder stops when the reviewed contract has no `linux-arm64` target.

The builder and assembler both check the full schema 1 contract. They verify the Go version, upstream revision,
source and patch digests, asset names, and the build and source keys for every target.
Only the Linux build key uses the contract version.
The builder checks the rebuilt binary and notices against the reviewed digests for its platform.

Set `mac` to the new Mac output directory and `linux="$scratch/release"` under the new `scratch`.
Assemble the reviewed release. For a reviewed contract with Linux ARM64, set `arm64` to the new Linux ARM64
output directory and add `--linux-arm64 "$arm64"`.

```sh
python3 -I tools/gatekeeper-contract "$PWD/gatekeeper-v$version" --darwin-arm64 "$mac" --linux-amd64 "$linux" \
  --patch "$patch" --contract "$reviewed"
```

The assembler stops unless you give exactly the targets in the reviewed contract.
It checks every staged asset against its reviewed digest. A mismatch stops assembly.
The new `gatekeeper.json` then matches the reviewed file.
Obtain maintainer approval before staging or publishing the release.
