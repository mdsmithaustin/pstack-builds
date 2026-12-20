# Rehearse a source restore

Use this drill to check the Git histories for PStack Gatekeeper and PStack Workshop. It uses a temporary test key. Production signing and restore approval stay with the maintainer. For a separate offline build trial, [rebuild the Workshop editor](REBUILD.md). Off-site certification remains pending.

## Run locally

1. [Stage both source histories](COLLECT.md) in `./source`. Review the unsigned selection and keep the directory private. The drill trusts your selection for GitHub approval evidence. Save the absolute path before you change directories.

   ```sh
   source_dir="$PWD/source"
   ```

2. In the same shell, switch to a separate trusted PStack Builds checkout with Python 3.10 or later, Git, and OpenSSL. Keep its `tools/restore` and `BOOTSTRAP.md` together. Use private temporary storage on Linux or macOS with [exclusive rename support](BOOTSTRAP.md).
3. Disable networking. From the trusted checkout, pass the path to your staged directory.

   ```sh
   python3 -I tools/source-drill "$source_dir"
   ```

4. Require exit zero and `Source rehearsal passed`. Compare both selected commits, both trees, and the tested PStack head with `selection.json`. Stop on any difference or a nonzero exit. Collect a fresh selection if the files disagree.

The drill includes only the selection, both bundles, the guide, and the verifier. It deletes the private test key before it checks the signed copy. The trusted verifier checks the copy and unpacks it. Git checks both histories in bare clones without running archived code. The drill discards the temporary files on exit. Keep the original inputs for another run.

## Run in Actions

On protected `main` in `mdsmithaustin/pstack-builds`, select **Actions**, then **Rehearse source recovery**. Enter the full merged PStack commit SHA. The job collects online at the selected PStack revision and the workflow's own Builds revision.

Require a successful job and `Source rehearsal passed`. A skipped job gives no result. Compare both selected commits and the tested PStack tree across the collection and rehearsal logs. The rehearsal also prints the Builds tree and tested PStack head. The collector omits those values from its log. The runner discards `selection.json` when the job ends.

The runner retains network access. The workflow uploads no media and publishes no releases.
