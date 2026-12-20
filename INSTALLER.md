# Rehearse a Linux installer restore

Use a trusted PStack Builds checkout for both steps. Keep its revision and the selected PStack revision in your trial record.
This local trial leaves production signing and restore approval with the maintainer. Off-site certification remains pending.

## Collect online

From the Builds root, use Python 3.10 or later with HTTPS access to registry.npmjs.org.
Use a filesystem that supports exclusive directory renames with Linux `renameat2` or macOS `renamex_np`.
Choose a new directory outside Git in private storage. The example uses a temporary parent.

```sh
trial=$(mktemp -d)
python3 -I tools/installer collect "$trial/inputs"
```

Stop on a nonzero exit or a missing `Collected 4 installer archives` message.
Keep both npm manifests and all four tarballs together.
For recovery media, include all six files in the [candidate inventory](BOOTSTRAP.md).
Use the lock file for archive origins and licenses. Retain the Builds checkout, PStack sources and Linux environment separately.

## Exercise offline

1. Use an isolated Linux x86-64 runner with Python 3.11 or later, Git, Node 26.13.1 and its bundled npm and npx on a trusted absolute PATH.
   Start with an empty home and an executable temporary filesystem.
2. Verify the restored files and checkout against trusted records before executing any code.
   Set `inputs` to the absolute path of the restored installer directory and `pstack` to the verified PStack checkout root.
   The command executes that checkout's `tools/probe-subagent-install.py`.
3. Disable external traffic and DNS on the runner. Record the isolation settings and a failed connectivity check.
   The command puts npm offline. The caller must enforce network isolation for all processes.
4. From the Builds root, run the trial.

   ```sh
   python3 -I tools/installer exercise "$inputs" "$pstack"
   ```

5. Require exit zero and JSON reporting `skills@1.11.0`, both `copy` and `symlink`, matching positive skill counts and `matched` integrations.
   Save the JSON. The command deletes the temporary installs and private npm cache.
   On failure, check the inputs and environment before repeating the trial.

For a separate check of the JSON against the checkout, repeat the trial on the isolated runner.
Run `python3 -I tests/installer_trial.py "$inputs" "$pstack"` and require exit zero with the same result.
