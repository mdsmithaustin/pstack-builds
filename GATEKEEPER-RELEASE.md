# Build the Gatekeeper release for Apple silicon

Use a trusted PStack Builds checkout on macOS with native Python 3.12 or later,
Go 1.25.0 for darwin/arm64, Git, and the Xcode command line tools.
Keep production credentials off the builder.
Set `pstack` to a local clone of [PStack](https://github.com/mdsmithaustin/pstack)
that contains commit `f640bc52f3cbae02c189fe15e5dcdd5757a66551`.
The builder checks out that commit in a temporary clone and builds with its
Gatekeeper wrapper in a disposable home, cache, and Go module cache.

## Rebuild from the source asset

Download `no-mistakes-91d52d7b.tar.gz` from the PStack Builds release
`gatekeeper-macos-arm64-f640bc52f`. Set `source` to the downloaded file path.
Choose a new output directory under an existing parent.

```sh
output="$PWD/gatekeeper-macos-arm64-f640bc52f"
python3 -I tools/gatekeeper-release "$pstack" "$output" --source "$source"
```

The builder checks the source digest before unpacking it.
Go fetches the locked modules from `proxy.golang.org` only and checks them against `go.sum`.
It never downloads NoMistakes and disables the checksum database and version control fetches.
The wrapper applies the PStack patch, runs the `TestPstack` tests in eight packages,
and builds the binary with cgo enabled.

## Build offline from a local module proxy

Set `proxy` to a retained Go module proxy directory for the same source.
Use the same `pstack` and `source` variables and a fresh `output` path.

```sh
python3 -I tools/gatekeeper-release "$pstack" "$output" --source "$source" --proxy "$proxy"
```

Go then reads modules only from that directory.

## Verify and distribute

Stop on a nonzero exit or a missing file. The builder leaves existing destinations intact.
Check the tag, PStack revision, build key `f7a0022e15820ca6aa090d15`, asset sizes,
and SHA-256 values in `$output/release.json`.
Reject any digest mismatch or missing checksum output.

```sh
shasum -a 256 "$output"/pstack-gatekeeper-* "$output"/no-mistakes-*
```

- `pstack-gatekeeper-darwin-arm64` must match `0708c8dcab2b25ab116d14100867db6736a34fa8caedbacab190f1761a0a311c`.
- `pstack-gatekeeper-notices.txt` must match `7110e7768fa795707e6b731359d1835aad930ea9ffeb1d851efed75c61d5332c`.
  It holds the NoMistakes MIT license, the Go license, and the license files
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

## Run the release test

Set `PSTACK_REPO` and `PSTACK_GATEKEEPER_SOURCE` to the same paths.
Add `PSTACK_GATEKEEPER_PROXY` to test the offline build.
Require a nonempty run with `OK`, exit zero, and no skips.

```sh
PSTACK_REPO="$pstack" PSTACK_GATEKEEPER_SOURCE="$source" python3 -B -m unittest discover -s tests -p test_gatekeeper_release.py -v
```
