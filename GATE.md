# Rehearse the Gatekeeper build offline

Use a trusted PStack Builds checkout with Python 3.10 or later, OpenSSL, and local Docker.
Use the same Docker image store type as the collector and enable Linux AMD64 containers.
Keep the trial private. Production signing and restore approval stay with the maintainer.

1. Set `media` to the [signed trial directory](BOOTSTRAP.md).
   Set `public_key` to the independently stored public test key.
   The inventory must include these inputs.

   * Use `selection.json` and `pstack.bundle` from [source collection](COLLECT.md) for PStack PR 701,
     commit `884b44ae4e5d640855115e695a2c9018df8f17b4`.
   * Keep all four [Linux image files](ENVIRONMENT.md) under `linux/`.
   * Include `go1.25.0.linux-amd64.tar.gz`, the pinned `no-mistakes.tar.gz`, and `modules.tar.gz`.
     Store the Go file proxy contents at the root of the modules archive.

2. Disable external networking. Run this command from the trusted checkout.

   ```sh
   python3 -I tools/gate-rehearsal "$media" "$public_key"
   ```

3. Require exit zero and a JSON report with two matching `builds`.
   Save the report with the checkout revision.
   Check the image ID against the receipt and confirm network `none` and both DNS and TCP errors.
   Compare the legacy build ID, version, and SHA-256 values for the input inventory, license, and executable.
   Require both `missing rejected` and `changed rejected` in each build.
   Stop if evidence is missing or the command exits nonzero.

The trusted verifier authenticates and unpacks the media before Docker loads the image.
Each build uses a fresh container with read-only inputs and empty caches.
The pinned recipe runs `TestPstack` in eight packages.
Go logs module downloads from the local file proxy.
After each build, the driver removes a module and then substitutes different bytes in the disposable copy.
Both attempts must fail the recipe's inventory check.

Docker retains the loaded image. The command leaves no gate registration.
The report covers the legacy engine only. Release qualification and off-site certification remain pending.
