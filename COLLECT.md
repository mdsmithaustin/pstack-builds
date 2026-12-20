# Stage both source histories

Use a trusted PStack Builds checkout with Python 3.10 or later, Git, and public access to GitHub. Choose a new output path under a private directory. The collector uses `tools/restore` to prevent replacement of existing directories. Use a filesystem that supports exclusive directory renames with Linux `renameat2` or macOS `renamex_np`. Keep earlier release bundles for rollback.

1. Get the full lowercase merge SHA for a PStack PR and the full PStack Builds SHA on protected `main`. Both commits must be on the first-parent history of their official repositories.
2. Run the collector with those SHAs. This example uses PStack PR 698 and PStack Builds PR 1.

   ```sh
   python3 -I tools/collect --pstack=93ed146af433de3bd46abe4531064c48f3921f2e --builds=2446eb765dde00d0bd18bc2ba69ca2d8b966dc35 --output ./source
   ```

3. Stop on a nonzero exit. On success, compare the printed commits and tree with `source/selection.json`. Review the PR number, head, base, test merge, check IDs, and workflow run IDs.
4. Keep `selection.json`, `pstack.bundle`, and `pstack-builds.bundle` together. Each bundle holds the tracked tree at `selected` and its full ancestor history. The PStack bundle also includes `tested`, the PR head. The collector verifies each bundle in a fresh bare clone.
5. Review the files and their history for sensitive data and license restrictions. Use the [local recovery guide](BOOTSTRAP.md) to allowlist approved files. The selection record is unsigned. Source collection alone does not qualify a build or authorize publication.

## Resolve a rejected selection

Use a same-repository PStack PR into protected `main`. The active rules must require GitHub Actions checks `skills` and `skill-checks`. The collector also requires `skills-integrations / verify` in the same lint run as `skills`. The collector rejects any required check outside those three or from another provider. All three must succeed on the PR head before the PR merges.

GitHub can return empty PR lists for completed runs. The collector checks the repository, branch, head SHA, and run times for each workflow. Each selected check needs a distinct positive ID and must finish within its workflow run. Workflow runs need distinct positive run IDs and check suite IDs. The collector matches each check to its run by suite ID.

When a check or workflow includes a PR link, the PR number, both commit SHAs, base branch, and any supplied head branch must match. The collector verifies the integration workflow's test merge against the PR number, base, head, and selected tree.

If the tested base differs from the merge parent or the PR head lacks that base, select a PR tested against the current base. If the two tree IDs differ, review the changes and test a new PR. Even a documentation change can affect distributed files.

If GitHub limits requests or a branch advances during collection, retry with a fresh output path. The collector rejects paginated responses and requires exactly one result for each named check. Never substitute a branch name or a fork.

## Check a selection in Actions

Under **Actions**, select **Collect source** on protected `main` in `mdsmithaustin/pstack-builds`. Enter the PStack merge SHA and run the workflow. Check the log for both commits and the tested tree. A failed or skipped job gives no verification.

The workflow uses its own commit for PStack Builds. It discards the runner's files after the job. Run the local command to retain the bundles.
