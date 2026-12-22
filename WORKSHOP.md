# Rehearse the patched Workshop editor offline

Use a trusted PStack Builds checkout with Python 3.10 or later, OpenSSL and local Docker.
Enable Linux AMD64 containers and use the collector's Docker image store type.
Keep inputs, logs and results private. Production signing and restore approval stay with the maintainer.

1. Set `media` to the [signed trial directory](BOOTSTRAP.md) and `public_key` to the independently stored public test key.
   Check that the inventory includes these files.

   * Use `selection.json` and `pstack.bundle` from [source collection](COLLECT.md) for one reviewed merge.
     Choose PR 731 at `9dc94cf5cf4d27cf62a450932b274b626e60b460` for the renamed PStack Workshop editor.
     For the earlier pilot, use PR 703 at `5e6451bca2f03aeb6fa909f2fc6becb7b5ad3798`.
     The driver rejects other pairs and checks each archive against the digest pinned for that merge.
   * Keep the four [Linux image files](ENVIRONMENT.md) under `linux/`.
   * Use the collection recipe in `tools/rebuild_workshop.md` at the selected PStack commit
     with the Linux image. Archive the resulting `source/` directory as `workshop-linux-source.tar.gz`
     and `reference/` as `workshop-linux-reference.tar`. Preserve both directory names and file modes.
     Use only the collected files. The driver checks the source and frozen store against
     a pinned inventory of file paths, modes and SHA-256 hashes. Archive order and timestamps
     can change. If the inventory check fails, restore the original collection and retry.

2. Disable external networking. Run the command at the trusted checkout root.

   ```sh
   python3 -I tools/workshop-rehearsal "$media" "$public_key"
   ```

3. Stop on a nonzero exit or missing evidence. Save the JSON report with the checkout revision.
   Check that `pstack` matches the selected commit. Check the image ID against the receipt and require network `none`.
   Require two matching builds with the same byte count and SHA-256, DNS and TCP denial,
   and successful listener, brief and Figma checks. Each build must reject a missing runtime
   dependency and a changed archive digest.

The driver authenticates all objects before loading the image. Each fresh container gets only
the Git bundle, a fresh archive of verified source files and store, and verified runtime tarballs.
The driver unpacks the archive separately and checks the Git revision and clean checkout
before running the recipe. The published npm editor and previous `dist/` output stay outside the container.
The trial checks the prepared CLI, client and server against the rebuilt package in a disposable session.
Docker retains the image. Browser parity, release qualification and off-site certification remain pending.
