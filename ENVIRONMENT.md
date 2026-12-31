# Retain the Linux build image

Use this local trial for PStack Gatekeeper and PStack Workshop. Run the commands
from a trusted PStack Builds checkout on Linux or macOS with Python 3.14 or later.
Use a local Docker Engine with BuildKit and Linux AMD64 support. Use the same
Docker image store type for collection and recovery so image IDs match.

## Collect online

Review `tools/workshop/Dockerfile` and record the checkout commit. The definition
pins Ubuntu and Node by digest. Ubuntu package versions can change on a later
build. Keep the exact image with its layers and package list.

The image unpacks archives with `bsdtar`. Ubuntu 26.04's GNU `tar` needs the `openat2` system call,
which x86-64 emulation on an Apple silicon Mac does not provide.

Choose a new directory outside Git under an existing private directory.
The destination filesystem must support exclusive directory renames.
The host must provide Linux `renameat2` or macOS `renamex_np`.
Stop if the command exits nonzero or prints no image ID.

```sh
media=$(mktemp -d)/environment
tools/environment collect "$media"
```

Move the directory to private local storage before temporary files expire.
Keep `linux-image.tar`, `Dockerfile`, `packages.tsv`, and `receipt.json` together.
Include all four files in the [recovery inventory](BOOTSTRAP.md).
Retain Go, Java, Chromium, and TLC separately. The image includes browser libraries.

## Exercise offline

Use only the trusted local output or files authenticated and unpacked with
[the recovery procedure](BOOTSTRAP.md). The receipt detects changes to the other
files. It cannot authenticate the image. Set `media` to the retained directory.
Disable external networking on the recovery host.

```sh
tools/environment exercise "$media"
```

Stop on a nonzero exit. The command checks the digests before Docker loads the
untagged image. It runs the expected image ID without pulls or host mounts and
compares the installed packages with the inventory.

Save the JSON report. Check for Ubuntu 26.04 on Linux AMD64, Python 3.14 or later, Node 26.13.1,
ABI 147, a nonzero UID, network `none`, dropped capabilities `ALL`, and both
DNS and TCP errors. This trial leaves the image in Docker. It does not qualify
either product for release.

## Test the round trip

On an online build host, run the Docker test and the damaged media test.
A nonzero exit, a skipped test, or a missing `OK` means verification is incomplete.

```sh
PSTACK_TEST_LINUX_MEDIA=1 python3 -B -m unittest discover -s tests -p test_environment.py -v
```
