import contextlib
import hashlib
import http.client
import io
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PSTACK = "mdsmithaustin/pstack"
BUILDS = "mdsmithaustin/pstack-builds"
RUN = subprocess.run


def git(directory, *args):
    return RUN(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                "-c", "commit.gpgsign=false", *args], cwd=directory,
               check=True, capture_output=True, text=True).stdout.strip()


class CollectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "out"
        self.responses = {}
        self.urls = {}
        self.previous = {}
        for repo in (PSTACK, BUILDS):
            directory = self.root / repo
            directory.mkdir(parents=True)
            self.urls[f"https://github.com/{repo}.git"] = directory.as_uri()
            git(directory, "init", "-b", "main")
            (directory / "fixture").write_text("old")
            git(directory, "add", "fixture")
            git(directory, "commit", "-m", "previous")
            self.previous[repo] = git(directory, "rev-parse", "HEAD")
            if repo == PSTACK:
                git(directory, "switch", "-c", "topic")
            (directory / "fixture").write_text(repo)
            git(directory, "commit", "-am", "new")
            if repo == PSTACK:
                self.head = git(directory, "rev-parse", "HEAD")
                git(directory, "update-ref", "refs/pull/698/head", self.head)
                git(directory, "switch", "main")
                git(directory, "merge", "--squash", "topic")
                git(directory, "commit", "-m", "squash")
            (directory / ".env").write_text("private")
            (directory / "fixture").write_text("dirty")
            self.responses[repo] = {"full_name": repo, "fork": False, "default_branch": "main"}
            self.responses[repo + "/branches/main"] = {
                "name": "main", "protected": True, "commit": {"sha": git(directory, "rev-parse", "HEAD")},
                "protection": {"required_status_checks": {"contexts": []}},
            }
        self.commit = self.responses[PSTACK + "/branches/main"]["commit"]["sha"]
        self.builds = self.responses[BUILDS + "/branches/main"]["commit"]["sha"]
        self.required = [{"context": name, "integration_id": 15368} for name in ("skills", "skill-checks")]
        self.responses[PSTACK + "/rules/branches/main?per_page=100"] = [
            {"type": "required_status_checks", "parameters": {"required_status_checks": self.required}}]
        self.pr = {"number": 698, "merge_commit_sha": self.commit, "state": "closed",
                   "created_at": "2026-12-20T09:00:00Z", "merged_at": "2026-12-20T10:00:00Z",
                   "base": {"ref": "main", "sha": self.previous[PSTACK], "repo": self.responses[PSTACK]},
                   "head": {"sha": self.head, "ref": "topic", "repo": self.responses[PSTACK]}}
        self.responses[f"{PSTACK}/commits/{self.commit}/pulls?per_page=100"] = [self.pr]
        self.jobs = []
        self.runs = []
        for i, workflow in enumerate(("lint", "skill-checks"), 1):
            self.runs.append({
                "head_branch": "topic", "created_at": "2026-12-20T09:01:00Z",
                "updated_at": "2026-12-20T09:02:00Z",
                "id": i, "check_suite_id": i, "event": "pull_request", "head_sha": self.head,
                "head_repository": self.responses[PSTACK], "path": f".github/workflows/{workflow}.yml",
                "status": "completed", "conclusion": "success",
                "pull_requests": [{"number": 698, "head": {"sha": self.head},
                                   "base": {"ref": "main", "sha": self.previous[PSTACK]}}],
            })
        self.reference = {"sha": "c" * 40, "ref": "refs/pull/698/merge",
                          "path": PSTACK + "/.github/workflows/integration-build.yml@" + "c" * 40}
        self.runs[0]["referenced_workflows"] = [self.reference]
        self.merge = {"parents": [{"sha": self.previous[PSTACK]}, {"sha": self.head}],
                      "tree": {"sha": git(self.root / PSTACK, "rev-parse", "topic^{tree}")}}
        self.responses[PSTACK + "/git/commits/" + "c" * 40] = self.merge
        for i, name in enumerate(("skills", "skill-checks", "skills-integrations / verify"), 1):
            self.jobs.append({"id": i, "name": name, "status": "completed", "conclusion": "success",
                              "head_sha": self.head, "app": {"id": 15368, "slug": "github-actions"},
                              "completed_at": "2026-12-20T09:01:59Z", "pull_requests": [],
                              "check_suite": {"id": 2 if i == 2 else 1}})
        self.responses[f"{PSTACK}/commits/{self.head}/check-runs?filter=latest&per_page=100"] = {
            "total_count": 3, "check_runs": self.jobs}
        self.responses[f"{PSTACK}/actions/runs?event=pull_request&head_sha={self.head}&per_page=100"] = {
            "total_count": 2, "workflow_runs": self.runs}

    def invoke(self, commit=None, builds=None):
        def local_git(command, **kwargs):
            return RUN([self.urls.get(arg, arg) for arg in command], **kwargs)

        def request(method, path, headers):
            self.assertEqual(method, "GET")
            self.assertEqual(set(headers), {"User-Agent"})
            data = self.responses[path.removeprefix("/repos/")]
            response.read.return_value = json.dumps(data).encode()

        argv = ["tools/collect", "--pstack", commit or self.commit, "--builds", builds or self.builds,
                "--output", str(self.output)]
        with patch.object(sys, "argv", argv), patch.object(subprocess, "run", local_git), \
                patch.object(http.client, "HTTPSConnection") as connection, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            connection.return_value.request.side_effect = request
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = ""
            self.err = err
            runpy.run_path(str(ROOT / "tools/collect"), run_name="__main__")
            for call in connection.call_args_list:
                self.assertEqual(call.args[0], "api.github.com")

    def reject(self, **args):
        with self.assertRaises(SystemExit) as failure:
            self.invoke(**args)
        self.assertNotEqual(failure.exception.code, 0)
        self.assertFalse(self.output.exists())

    def test_restore_both_histories_without_origins(self):
        self.invoke()
        shutil.rmtree(self.root / "mdsmithaustin")
        report = json.loads((self.output / "selection.json").read_text())
        for repo, commit in ((PSTACK, self.commit), (BUILDS, self.builds)):
            name = repo.split("/")[1]
            bundle = self.output / (name + ".bundle")
            record = report["repositories"][name]
            self.assertEqual(record["sha256"], hashlib.sha256(bundle.read_bytes()).hexdigest())
            self.assertEqual(record["size"], bundle.stat().st_size)
            restored = self.root / name
            git(self.root, "clone", "--bare", str(bundle), str(restored))
            git(restored, "fsck", "--full", "--strict")
            self.assertEqual(git(restored, "rev-parse", "selected"), commit)
            self.assertEqual(git(restored, "rev-parse", "selected^"), self.previous[repo])
            self.assertEqual(git(restored, "ls-tree", "--name-only", "selected"), "fixture")
            self.assertEqual(git(restored, "show", "selected:fixture"), repo)
            self.assertEqual(git(restored, "show", "selected^:fixture"), "old")
        pr = report["pull_request"]
        self.assertNotEqual(self.head, self.commit)
        self.assertEqual(pr["head"], self.head)
        self.assertEqual(pr["tree"], git(self.root / "pstack", "rev-parse", "tested^{tree}"))
        self.assertEqual(pr["tree"], report["repositories"]["pstack"]["tree"])
        self.assertEqual(set(pr["checks"]), {job["name"] for job in self.jobs})

    def test_verify_integration_merge_after_pr_links_expire(self):
        for run in self.runs:
            run["pull_requests"] = []
        for data, key, value in (
            (self.reference, "ref", "refs/pull/699/merge"),
            (self.merge["parents"][1], "sha", self.commit),
            (self.merge["tree"], "sha", self.commit),
            (self.runs[1], "head_branch", "other"),
            (self.runs[1], "updated_at", "2026-12-20T12:00:00Z"),
        ):
            with self.subTest(key=key), patch.dict(data, {key: value}):
                self.reject()
        self.invoke()
        report = json.loads((self.output / "selection.json").read_text())
        self.assertEqual(report["pull_request"]["test_merge"], self.reference["sha"])

    def test_identity_reject_split_lint_runs(self):
        self.runs[0]["id"] = None
        self.runs.append(dict(self.runs[0], check_suite_id=3))
        url = f"{PSTACK}/actions/runs?event=pull_request&head_sha={self.head}&per_page=100"
        self.responses[url]["total_count"] = len(self.runs)
        self.jobs[2]["check_suite"]["id"] = 3
        self.reject()
        self.runs[0]["id"] = 1
        self.runs[2]["id"] = 3
        self.reject()

    def test_identity_reject_invalid_ids(self):
        for records in (self.jobs, self.runs):
            for value in (None, records[0]["id"], True, 0):
                with self.subTest(name=records[1].get("name", "workflow"), value=value), \
                        patch.dict(records[1], id=value):
                    self.output = self.root / f"out-{records[1].get('name', 'workflow')}-{value}"
                    self.reject()

    def test_identity_reject_conflicting_link_branch(self):
        link = self.runs[0]["pull_requests"][0]
        self.jobs[0]["pull_requests"] = [dict(link, head={"sha": self.head, "ref": "other"})]
        self.reject()

    def test_reject_missing_check_suite(self):
        self.jobs[1]["check_suite"]["id"] = None
        self.runs[1]["check_suite_id"] = None
        self.reject()

    def test_reject_contradictory_check_links(self):
        self.runs[1]["pull_requests"] = []
        self.jobs[1]["pull_requests"] = [{"number": 699, "head": {"sha": self.head},
                                         "base": {"ref": "dev", "sha": self.previous[PSTACK]}}]
        self.reject()

    def test_reject_late_check(self):
        self.jobs[1]["completed_at"] = "2026-12-20T11:00:00Z"
        self.reject()

    def test_report_integration_and_head_trees(self):
        head_tree = self.merge["tree"]["sha"]
        self.merge["tree"]["sha"] = self.commit
        self.reject()
        for tree in (head_tree, self.commit):
            self.assertIn(tree, self.err.getvalue())

    def test_preserve_existing_empty_output(self):
        self.output.mkdir()
        with self.assertRaises(SystemExit) as failure:
            self.invoke()
        self.assertNotEqual(failure.exception.code, 0)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_preserve_concurrent_empty_output(self):
        write = Path.write_text

        def race(path, *args, **kwargs):
            if path.name == "selection.json":
                self.output.mkdir()
            return write(path, *args, **kwargs)

        with patch.object(Path, "write_text", race), self.assertRaises(SystemExit) as failure:
            self.invoke()
        self.assertNotEqual(failure.exception.code, 0)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_reject_non_commits_and_unmerged_pr(self):
        for value in ("main", self.commit[:12], "a" * 40 + "\n", "--help"):
            self.reject(commit=value)
        self.pr["merged_at"] = None
        self.reject()

    def test_reject_wrong_source_or_branch(self):
        for data, key, value in (
            (self.pr["head"], "repo", {"full_name": "other/pstack", "fork": True}),
            (self.pr["base"], "ref", "topic"), (self.pr, "merge_commit_sha", self.head),
            (self.responses[BUILDS], "fork", True), (self.responses[PSTACK], "default_branch", "dev"),
            (self.responses[PSTACK + "/branches/main"], "protected", False),
            (self.responses[BUILDS + "/branches/main"], "protected", False),
        ):
            with self.subTest(key=key, value=value), patch.dict(data, {key: value}):
                self.reject()

    def test_reject_bad_check_evidence(self):
        for data, key, value in (
            (self.required[0], "context", "other"), (self.required[1], "integration_id", 1),
            (self.jobs[0], "name", "missing"), (self.jobs[0], "status", "in_progress"),
            (self.jobs[1], "conclusion", "failure"), (self.jobs[2], "conclusion", "skipped"),
            (self.jobs[0], "head_sha", self.commit), (self.jobs[1]["app"], "id", 1),
            (self.runs[0], "path", "other.yml"), (self.runs[0], "event", "push"),
            (self.runs[0]["pull_requests"][0], "number", 699),
            (self.runs[1], "head_sha", self.commit),
        ):
            with self.subTest(key=key, value=value), patch.dict(data, {key: value}):
                self.reject()

    def test_reject_unreachable_builds_commit(self):
        self.reject(builds=self.head)

    def test_reject_shallow_history(self):
        source = self.root / BUILDS
        (source / ".git/shallow").write_text(self.builds + "\n")
        self.reject()

    def test_reject_changed_tested_base(self):
        for run in self.runs:
            run["pull_requests"][0]["base"]["sha"] = self.head
        self.reject()

    def test_tree_mismatch_reports_both_trees(self):
        source = self.root / PSTACK
        (source / "fixture").write_text("changed integration")
        git(source, "commit", "--amend", "-am", "different squash")
        changed = git(source, "rev-parse", "HEAD")
        self.responses[PSTACK + "/branches/main"]["commit"]["sha"] = changed
        self.pr["merge_commit_sha"] = changed
        self.responses[f"{PSTACK}/commits/{changed}/pulls?per_page=100"] = [self.pr]
        self.reject(commit=changed)
        for ref in ("HEAD", "topic"):
            self.assertIn(git(source, "rev-parse", ref + "^{tree}"), self.err.getvalue())
