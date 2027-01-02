import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
OLD = "91d52d7b96068808cfc2f49c872b81957028a3fc"
NEW = "46f4b652f05f35fcda211901efefd08d7ad57e9b"
PATCH = TOOLS / "gatekeeper/anyharness-0.2.1.patch"
UPSTREAM = "one\ntwo\nthree\nfour\n"
CONTEXT = b"""diff --git a/f b/f
--- a/f
+++ b/f
@@ -1,4 +1,5 @@
 one
 two
+pstack
 three
 four
"""
NO_CONTEXT = b"""diff --git a/f b/f
--- a/f
+++ b/f
@@ -1,0 +2 @@
+pstack
"""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class SourceSelection(unittest.TestCase):
    """Task: "refresh this repo from the latest upstream lavish and no-mistakes updates.\""""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.contract = runpy.run_path(str(TOOLS / "gatekeeper-contract"))
        self.tool = self.contract["release"]
        (self.root / "goroot").mkdir()
        (self.root / "goroot/LICENSE").write_text("go bsd\n")
        self.archives = {}
        for revision in (OLD, NEW):
            tree = self.root / "trees" / f"no-mistakes-{revision}"
            tree.mkdir(parents=True)
            (tree / "LICENSE").write_text("upstream mit\n")
            (tree / "f").write_text(UPSTREAM)
            archive = self.archives[revision] = self.root / f"{revision}.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                bundle.add(tree, tree.name)
            self.tool["SOURCES"][revision] = sha256(archive.read_bytes())

    def release(self, revision, patch_bytes, name, platform=("linux", "amd64")):
        real = subprocess.run

        def run(command, **options):
            if command[0] == "git":
                return real(command, **{**options, "env": None, "capture_output": True})
            stdout = ""
            if command[:2] == ["go", "env"]:
                stdout = "\n".join(("go1.27.5", *platform, str(self.root / "goroot"))) + "\n"
            elif command[:2] == ["go", "test"]:
                stdout = "".join(json.dumps(dict(Action="pass", Test="TestPstack",
                                                 Package="github.com/kunchenguid/no-mistakes/" + package)) + "\n"
                                 for package in self.tool["PACKAGES"])
            elif command[:2] == ["go", "build"]:
                Path(command[command.index("-o") + 1]).write_bytes((options["cwd"] / "f").read_bytes())
            return subprocess.CompletedProcess(command, 0, stdout=stdout)

        work, stage, output = (self.root / f"{name}{part}" for part in ("-work", "-stage", ""))
        work.mkdir()
        stage.mkdir()
        archive = self.archives[revision]
        args = type("Args", (), dict(source=archive, proxy=None, output=output))
        target = self.tool["next_target"](platform, "0.2.0", patch_bytes, self.tool["source_revision"](archive))
        with patch.object(subprocess, "run", side_effect=run), patch("shutil.which", return_value="/go/bin/go"):
            self.tool["release"](args, work, stage, lambda _: (target, patch_bytes))
        return output

    def test_source_archive_selects_the_revision(self):
        # The fake build copies the patched file into the binary.
        patched = "one\ntwo\npstack\nthree\nfour\n"
        for revision, patch_bytes in ((OLD, NO_CONTEXT.replace(b"-1,0", b"-2,0").replace(b"+2 ", b"+3 ")), (NEW, CONTEXT)):
            with self.subTest(revision=revision):
                output = self.release(revision, patch_bytes, revision[:8])
                self.assertEqual((output / "pstack-gatekeeper-linux-amd64").read_text(), patched)
                source = f"no-mistakes-{revision[:8]}.tar.gz"
                self.assertEqual((output / source).read_bytes(), self.archives[revision].read_bytes())
                self.assertEqual(json.loads((output / "release.json").read_bytes())["revision"], revision)
                self.assertIn(f"== NoMistakes {revision}\n", (output / "pstack-gatekeeper-notices.txt").read_text())

    def test_patch_without_context_is_refused_on_the_new_source(self):
        # Without the guard, Git applies an insertion after the last line even without --unidiff-zero.
        for line in ("1", "4", "04"):
            hunk = NO_CONTEXT.replace(b"-1,0", f"-{line},0".encode()).replace(b"+2 ", f"+{int(line) + 1} ".encode())
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "Use a patch with context lines"):
                self.release(NEW, hunk, f"misplaced-{line}")
            self.assertFalse((self.root / f"misplaced-{line}").exists())

    def test_unknown_source_is_refused(self):
        other = self.root / "other.tar.gz"
        other.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: other.tar.gz"):
            self.tool["source_revision"](other)

    def test_new_source_contract_reassembles_from_reviewed_metadata(self):
        amended = self.root / "anyharness.patch"
        amended.write_bytes(CONTEXT)
        inputs = {"-".join(platform): self.release(NEW, CONTEXT, "-".join(platform), platform)
                  for platform in self.tool["TARGETS"]}

        def assemble(name, inputs=inputs, **mode):
            output = self.root / name
            output.mkdir()
            self.contract["assemble_next"](inputs, output, amended, **mode)
            return output

        text = (assemble("candidate", version="0.2.0") / "gatekeeper.json").read_text()
        reviewed = json.loads(text)
        self.assertEqual((reviewed["revision"], reviewed["source"]["name"]), (NEW, "no-mistakes-46f4b652.tar.gz"))
        final = assemble("final", reviewed=reviewed)
        self.assertEqual((final / "gatekeeper.json").read_text(), text)
        self.assertEqual((final / "no-mistakes-46f4b652.tar.gz").read_bytes(), self.archives[NEW].read_bytes())
        with self.assertRaisesRegex(ValueError, "Contract does not match"):
            assemble("relabelled", reviewed={**reviewed, "revision": OLD})
        mixed = {**inputs, "linux-amd64": self.release(OLD, NO_CONTEXT, "old-linux")}
        with self.assertRaisesRegex(ValueError, "built from the same NoMistakes source"):
            assemble("mixed", inputs=mixed, version="0.2.0")


# Keys in the published contracts. A source_key does not depend on the version.
PUBLISHED_KEYS = {
    "0.1.0": {"linux-amd64": "4f75e91a893e1cd2e907b240"},
    "0.1.1": {"darwin-arm64": "f7a0022e15820ca6aa090d15", "linux-amd64": "669d348030a5d035be3c2378",
              "linux-arm64": "ec4d58aee387529d41f51006"},
    "0.2.0": {"darwin-arm64": "4af79e1b79640c3c9a011187", "linux-amd64": "bf6be1bbb766b813d0a3bc38",
              "linux-arm64": "54cec35e3b64d408d31d2edb"},
}
PUBLISHED_SOURCE_KEYS = {
    "0.1.1": {"darwin-arm64": "f7a0022e15820ca6aa090d15", "linux-amd64": "cf16f43d27d3e0ca97d10fe2",
              "linux-arm64": "ce87c8f9bf2f197e0cd9949c"},
    "0.2.0": {"darwin-arm64": "4af79e1b79640c3c9a011187", "linux-amd64": "61fb0bcef8ec402762ee62b9",
              "linux-arm64": "63cd2ebe148f8ad90b2095b9"},
}
PUBLISHED_INPUTS = {"0.1.0": ("anyharness.patch", OLD), "0.1.1": ("anyharness.patch", OLD),
                    "0.2.0": ("anyharness-46f4b652.patch", NEW)}
# The unpublished 0.2.0 trial from Go 1.25.0, before the engine reported custody.
TRIAL_KEYS = {"a713a1b424f6a9dc0825348a", "f2196b3a50f9192580082d84", "595182f2932fd30fbb9bf1a2",
              "12bdf03d1f305fd4663f9322", "5c64361b0a10fceb4eb621c7"}


class CacheKeys(unittest.TestCase):
    def test_cache_keys_keep_published_releases_and_are_new_for_0_2_1(self):
        """GATEKEEPER-RELEASE.md: "Reusing a key would leave an older binary in place.\""""
        tool = runpy.run_path(str(TOOLS / "gatekeeper-release"))
        candidate = Path(os.environ.get("PSTACK_GATEKEEPER_PATCH", PATCH)).read_bytes()
        source = os.environ.get("PSTACK_GATEKEEPER_SOURCE")
        revision = NEW if source is None else tool["source_revision"](Path(source))
        platforms = {"-".join(platform): platform for platform in tool["NEXT_TARGETS"]}
        used = set(TRIAL_KEYS)
        for version, (name, published_revision) in PUBLISHED_INPUTS.items():
            published = (TOOLS / "gatekeeper" / name).read_bytes()
            for target, key in PUBLISHED_KEYS[version].items():
                self.assertEqual(tool["next_target"](platforms[target], version, published, published_revision)["key"], key)
                used.add(key)
            for target, key in PUBLISHED_SOURCE_KEYS.get(version, {}).items():
                self.assertEqual(tool["source_key"](platforms[target], published, published_revision), key)
                used.add(key)
        for name, platform in platforms.items():
            target = tool["next_target"](platform, "0.2.1", candidate, revision)
            self.assertEqual(target["go"], "go1.27.5")
            self.assertTrue({target["key"], tool["source_key"](platform, candidate, revision)}.isdisjoint(used), name)
