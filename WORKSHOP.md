# Rehearse the patched Workshop editor offline

## Restore on Apple silicon

Use a trusted PStack Builds checkout on macOS 27.3.1 with native Python 3.14.7,
Git, OpenSSL, and `sandbox-exec`. Keep the trial private. Production signing
and restore approval stay with the maintainer. Off-site certification remains pending.

1. Set `media` to the [signed trial directory](BOOTSTRAP.md) and `public_key` to the separate public test key.
   Use [source collection](COLLECT.md) for PStack PR 754 at `aa9cfa6003cd22f2a575c5b679cc74b9524cc2ad`.
   Keep the original archives pinned in `tools/workshop-mac`.
   * Use `node-v26.13.1-darwin-arm64.tar.xz` and `chrome-headless-shell-mac-arm64.zip`.
   * Keep the [installer files](INSTALLER.md#collect-online) under `installer/` in `installer.tar.gz`.
   * Use `workshop-macos-source.tar.gz` with the collected `source/` and frozen store.
   * Use `workshop-macos-reference.tar` with only the runtime and Playwright tarballs under `reference/`.
     Exclude the published Lavish archive and any previous build output.
2. Disable external networking and leave loopback available. Run this command at the checkout root.

   ```sh
   python3 -I tools/workshop-mac "$media" "$public_key"
   ```

3. Stop on a nonzero exit or missing JSON evidence. Save the report with the Builds revision.
   Require two matching archive hashes and sizes, `dnsDenied` and `tcpDenied` both true,
   the same browser client hash, and a different saved edit in each trial.

Each trial uses a fresh private checkout. The pilot requires a `077` umask and
mode `0644` for `tools/workshop/README.md` and `tools/workshop/workshop.mjs`.
The driver verifies the rebuilt archive against the installed launcher's pin.
It runs the selected revision's `prebuilt.mjs` against the installed skill.
Only Node is on the consumer's path. The browser test checks the served client
on open and reopen, the saved edit, and refusal of an invalid archive and incomplete runtime.
The driver deletes both temporary installations and archives on exit.

## Rehearse on Linux AMD64

Use a trusted PStack Builds checkout with Python 3.14 or later, OpenSSL and local Docker.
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
   * For the optional PR 731 browser trial, include the Playwright 1.66.0 lock and tarballs
     in the reference archive. Keep the browser libraries in the Linux image.
     Include these files at the root of the signed inventory. The driver checks each SHA-256
     against the pins in `BROWSER_TOOLS`.

     * `chrome-headless-shell-linux64.zip` for Chrome Headless Shell 160.0.8195.19
     * `OpenJDK25U-jdk_x64_linux_hotspot_25.0.5.1_2.tar.gz` for Temurin 25
     * `tla2tools.jar` for TLC 1.7.4

2. Disable external networking. Run the command at the trusted checkout root.

   ```sh
   python3 -I tools/workshop-rehearsal "$media" "$public_key"
   ```

   To include the model and replay gate and full browser suite, use this command for PR 731.

   ```sh
   python3 -I tools/workshop-rehearsal --browser "$media" "$public_key"
   ```

3. Stop on a nonzero exit or missing evidence. Save the JSON report with the checkout revision.
   Check that `pstack` matches the selected commit. Check the image ID against the receipt and require network `none`.
   Require two matching builds with the same byte count and SHA-256, DNS and TCP denial,
   and successful listener, brief and Figma checks. Each build must reject a missing runtime
   dependency and a changed archive digest.
   With `--browser`, also require the `browser` report. Check for seven models, nine browser
   replays, eight scoped replays and Node test counts of 30, 24 and 18.

The driver authenticates all objects before loading the image. By default each fresh container gets only
the Git bundle, a fresh archive of verified source files and store, and verified runtime tarballs.
The driver unpacks the archive separately and checks the Git revision and clean checkout
before running the recipe. The published npm editor and previous `dist/` output stay outside the container.
The trial checks the prepared CLI, client and server against the rebuilt package in a disposable session.
With `--browser`, the driver also mounts the verified browser tools and test dependencies read-only.
It prepares a fresh consumer with the second build and runs `bash journeys/gate.sh` and `npm test`
once in `tests/workshop`. The browser trial covers Linux AMD64 only.
Docker retains the image. Browser parity, release qualification and off-site certification remain pending.
