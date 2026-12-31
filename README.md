# pstack-builds
This repository holds the Workshop application and the release tools for Workshop and Gatekeeper.
The [Workshop skill](https://github.com/mdsmithaustin/pstack/tree/main/skills/workshop) runs the prepared application.

[Run Workshop from source and test the application](tests/workshop/README.md).

[Rebuild the editor and test the recipe](tools/rebuild_workshop.md).

[Build the Workshop release for Apple silicon](WORKSHOP-RELEASE.md) from retained source.

[Build the Workshop release for Ubuntu x86-64 or ARM64](WORKSHOP-LINUX-RELEASE.md) from retained source.

[Build the Gatekeeper release for Apple silicon or Linux x86-64](GATEKEEPER-RELEASE.md) from retained source
and [assemble its versioned contract](GATEKEEPER-RELEASE.md#assemble-the-versioned-contract).

[Prepare and reproduce the next Gatekeeper release](GATEKEEPER-RELEASE.md#prepare-the-next-release)
from an amended patch, optionally adding Linux ARM64.

[Stage both source histories](COLLECT.md) and [rehearse a source restore](DRILL.md) with a temporary test key.

[Retain and exercise the Linux build image](ENVIRONMENT.md) for both products.

[Rehearse the Linux installer restore](INSTALLER.md) with the pinned skills installer.

[Rehearse two offline Gatekeeper builds](GATE.md) with signed Linux trial media.

[Rebuild the Workshop editor](REBUILD.md) twice offline and compare the archives with npm.

[Restore Workshop on Apple silicon](WORKSHOP.md#restore-on-apple-silicon) with signed Mac trial media.

[Rehearse the patched Workshop build and server](WORKSHOP.md) with signed Linux trial media.

See [Recover a local PStack candidate](BOOTSTRAP.md) for collection, signing, and authenticated offline restore.

[`toolchain.json`](toolchain.json) holds the minimum and pinned toolchain versions. The recovery tests fail when
another file disagrees. PStack holds the same minimums and warns weekly when they differ.

Run the recovery tests with Python 3.14 or later, Git, and OpenSSL installed.

```sh
python3 -B -m unittest discover -s tests -v
```

The command must report tests run and `OK` with exit zero. An empty test run or nonzero exit fails verification.
