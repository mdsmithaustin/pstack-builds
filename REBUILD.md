# Rebuild the Workshop editor

Use this trial to compare two builds of unmodified Lavish with the npm release.
The trial accepts only the PStack PR 700 merge, `247c35127050615dfaac658c32e3dfa2f15037ed`.
It uses Ubuntu 24.04 on Linux x86-64 and Node 26.13.1.

## Run locally

1. Use a trusted PStack Builds checkout with Python 3.10 or later, Git, OpenSSL, and local Docker.
   Docker must support Linux AMD64 containers, BuildKit, and `volume-subpath`.
2. [Stage both source histories](COLLECT.md) in a private directory.
   Substitute the PR 700 merge SHA above for the example PStack SHA.
   Review the unsigned selection. Save the absolute path before you change directories.

   ```sh
   source_dir="$PWD/source"
   ```

3. Switch to the root of a clean, trusted PStack Builds checkout that contains `tools/rebuild`.
   Record the commit that supplies the driver and Dockerfile. Stop if either command fails or Git reports changes.

   ```sh
   git status --porcelain
   git rev-parse HEAD
   ```

4. Run the driver from that checkout.

   ```sh
   python3 -I tools/rebuild "$source_dir"
   ```

5. Require exit zero and `Identical editor archives`. Check both selected revisions and the tested head.
   Record the archived Builds revision separately from the executing commit in step 3.
   The archived revision can predate the driver. Keep the inventory and archive hashes in your trial record.
   On a nonzero exit, check the last reported stage. Repeat with a fresh collection after correcting the problem.

## Run in Actions

On protected `main` in `mdsmithaustin/pstack-builds`, select **Actions**, then **Rebuild the Workshop editor**.
Enter the full PStack SHA above. The job uses the workflow commit for PStack Builds.
Require a successful job and the same comparison result as the local run. A skipped job gives no result.

## Interpret the result

The [source drill](DRILL.md) restores the histories with a temporary test key.
Docker builds the environment online. A separate container collects dependencies online.
Each source build starts with a fresh output volume and read-only source inputs.
Docker disables networking for both builds, the npm reference build, and the comparison.
Keep the `network=none` and `DNS denied, TCP denied` lines for each source build and the reference build.
The recipe tests DNS for `registry.npmjs.org` and TCP to `1.1.1.1:443`.
A missing or unsuccessful probe fails the trial.

Both archives must match byte for byte. The recipe checks the published and rebuilt archives against their pins.
Only the published CLI embeds analytics defaults. Any unexplained difference fails the trial.

The driver discards the trial volumes on normal exit. Docker can retain the environment image and build cache.
The job uploads no artifacts and publishes no release. Production signing and restore approval stay with the maintainer.
Run the [patched Workshop rehearsal](WORKSHOP.md) separately. Off-site certification remains pending.
