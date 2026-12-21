# Rehearse the Gatekeeper build offline

Use a trusted PStack Builds checkout with Python 3.10 or later, OpenSSL, and local Docker.
Use the same Docker image store type as the collector and enable Linux AMD64 containers.
Keep the trial private. Production signing and restore approval stay with the maintainer.

## Prepare the archives online

Use the [PStack PR 701 recipe](https://github.com/mdsmithaustin/pstack/blob/884b44ae4e5d640855115e695a2c9018df8f17b4/tools/integrations/gate.md).
Run these commands from that PStack revision with Python 3.12 or later, Go 1.25.0, Git, curl, and tar.
Stop on any nonzero exit or missing archive.

```sh
work=$(mktemp -d)
python3 -IB tools/integrations/gate.py collect --output "$work/inputs"
cp "$work/inputs/no-mistakes.tar.gz" "$work/no-mistakes.tar.gz"
tar -czf "$work/modules.tar.gz" -C "$work/inputs/proxy" .
```

Use both archives at the root of `$work` in the [signed trial directory](BOOTSTRAP.md).
Keep the collection and its inventory private.

## Run offline from PStack Builds

1. Set `media` to the [signed trial directory](BOOTSTRAP.md).
   Set `public_key` to the independently stored public test key.
   The inventory must include these inputs.

   * Use `selection.json` and `pstack.bundle` from [source collection](COLLECT.md) for PStack PR 701,
     commit `884b44ae4e5d640855115e695a2c9018df8f17b4`.
   * Keep all four [Linux image files](ENVIRONMENT.md) under `linux/`.
   * Include `go1.25.0.linux-amd64.tar.gz`, the pinned `no-mistakes.tar.gz`, and `modules.tar.gz`.
     Store the Go file proxy contents at the root of the modules archive.
     Include only the files from the pinned recipe and their parent directories.
     If the rehearsal reports an unexpected module proxy inventory, compare the file names
     and contents with a fresh collection from the pinned revision.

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
The rehearsal checks the proxy file names and digests against `MODULE_MANIFEST` before Docker starts.
Each build uses a fresh container with read-only inputs and empty caches.
It unpacks Go and the proxy into separate directories before cloning PStack.
The pinned recipe runs `TestPstack` in eight packages.
Go logs module downloads from the local file proxy.
After each build, the driver removes a module and then substitutes different bytes in the disposable copy.
Both attempts must fail the recipe's inventory check.

Docker retains the loaded image. The command leaves no gate registration.
The report covers the legacy engine only. Release qualification and off-site certification remain pending.

## Run the signed media test

Use the same paths in the trusted PStack Builds checkout.
Require a nonempty run with `OK`, exit zero, and no skips.

```sh
PSTACK_GATE_MEDIA="$media" PSTACK_GATE_KEY="$public_key" python3 -B -m unittest discover -s tests -p test_gate_rehearsal.py -v
```
