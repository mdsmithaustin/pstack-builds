# Rehearse the patched Workshop editor offline

Use a trusted PStack Builds checkout with Python 3.10 or later, OpenSSL and local Docker.
Enable Linux AMD64 containers and use the collector's Docker image store type.
Keep inputs, logs and results private. Production signing and restore approval stay with the maintainer.

1. Set `media` to the [signed trial directory](BOOTSTRAP.md) and `public_key` to the independently stored public test key.
   Check that the inventory includes these files.

   * Use `selection.json` and `pstack.bundle` from [source collection](COLLECT.md) for PStack PR 703,
     commit `5e6451bca2f03aeb6fa909f2fc6becb7b5ad3798`.
   * Keep the four [Linux image files](ENVIRONMENT.md) under `linux/`.
   * Use the [PStack collection recipe](https://github.com/mdsmithaustin/pstack/blob/5e6451bca2f03aeb6fa909f2fc6becb7b5ad3798/tools/rebuild_workshop.md)
     with the Linux image. Archive the resulting `source/` directory as `workshop-linux-source.tar.gz`
     and `reference/` as `workshop-linux-reference.tar`. Preserve both directory names and file modes.

2. Disable external networking. Run the command at the trusted checkout root.

   ```sh
   python3 -I tools/workshop-rehearsal "$media" "$public_key"
   ```

3. Stop on a nonzero exit or missing evidence. Save the JSON report with the checkout revision.
   Check the image ID against the receipt and require network `none`.
   Require two matching builds with the same byte count and SHA-256, DNS and TCP denial,
   and successful listener, brief and Figma checks. Each build must reject a missing runtime
   dependency and a changed archive digest.

The driver authenticates all objects before loading the image. Each fresh container gets only
the Git bundle, source archive and verified runtime tarballs. The npm editor stays outside.
The trial checks the prepared CLI, client and server against the rebuilt package in a disposable session.
Docker retains the image. Browser parity, release qualification and off-site certification remain pending.
