import base64
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[1] / "tools/workshop-rehearsal"
ORIGINAL = "5e6451bca2f03aeb6fa909f2fc6becb7b5ad3798"
RENAMED = "9dc94cf5cf4d27cf62a450932b274b626e60b460"
RENAMED_DIGEST = "30c7060b54f3400b03a799fc1ceada31a912916bff6a44ba80c6f21c8334601f"
PILOT = "bbf3c3ee77da00aaef2c2869a5afd2dfb712bcbac85c5c6f242f01faa9697c91"


class WorkshopRehearsal(unittest.TestCase):
    def test_only_reviewed_merges_select_an_archive(self):
        digest = runpy.run_path(str(CLI))["pilot_digest"]
        self.assertEqual(digest(ORIGINAL, 703), PILOT)
        self.assertEqual(digest(RENAMED, 731), RENAMED_DIGEST)
        for commit, number in [(ORIGINAL, 731), (RENAMED, 703), ("0" * 40, 731), (RENAMED, 731.0)]:
            with self.subTest(commit=commit, number=number), self.assertRaises(ValueError):
                digest(commit, number)

    def test_bad_signature(self):
        """WD-1 "Verify the signed inventory using the independently retained public key." """
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "media"
            media.mkdir()
            (media / "inventory.json").write_text("{}")
            (media / "inventory.sig").write_bytes(b"bad")
            key = Path(tmp) / "trial.pub"
            key.write_text("wrong key")
            result = subprocess.run([sys.executable, "-I", CLI, media, key], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"signature verification failed", result.stderr)

    def test_runtime_only(self):
        """WD-4 "Repeat from scratch with the published Lavish tarball and prior editor output physically absent." """
        stage = runpy.run_path(str(CLI))["stage_runtime"]
        packages = {"": {}}
        files = {"reference/project/workshop/editor/dist/cli.mjs": b"old"}
        for name in ("lavish-axi", "dependency"):
            data = name.encode()
            digest = hashlib.sha512(data).digest()
            packages["node_modules/" + name] = {"integrity": "sha512-" + base64.b64encode(digest).decode()}
            files["reference/" + digest.hex() + ".tgz"] = data
        lock = json.dumps({"packages": packages}).encode()
        files["reference/project/workshop/package-lock.json"] = lock
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.tar"
            runtime = Path(tmp) / "runtime"
            with tarfile.open(reference, "w") as archive:
                for name, data in files.items():
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))
            with patch.dict(stage.__globals__, LOCK=hashlib.sha256(lock).hexdigest()):
                stage(reference, runtime)
            self.assertEqual([p.read_bytes() for p in runtime.iterdir()], [b"dependency"])

    def test_incomplete_or_different_second_build(self):
        compare = runpy.run_path(str(CLI))["compare"]
        good = ['{"dnsDenied":true,"tcpDenied":true}', PILOT, "123",
                "Packed Workshop listener, brief and Figma routes passed.",
                "missing dependency rejected", "changed digest rejected"]
        for index, wrong in enumerate(["{}", "0" * 64, "124", "", "failed", ""]):
            second = good.copy()
            second[index] = wrong
            with self.subTest(index=index), patch.object(subprocess, "check_output",
                                                        side_effect=["\n".join(good), "\n".join(second)]):
                with self.assertRaises(ValueError):
                    compare("image", Path("/inputs"), ORIGINAL, PILOT)

    def test_renamed_build_rejects_two_matching_original_archives(self):
        compare = runpy.run_path(str(CLI))["compare"]
        original = "\n".join(['{"dnsDenied":true,"tcpDenied":true}', PILOT, "123",
                              "Packed Workshop listener, brief and Figma routes passed.",
                              "missing dependency rejected", "changed digest rejected"])
        with patch.object(subprocess, "check_output", return_value=original), self.assertRaises(ValueError):
            compare("image", Path("/inputs"), RENAMED, RENAMED_DIGEST)

    @unittest.skipUnless(os.getenv("PSTACK_WORKSHOP_MEDIA"), "requires signed local media and Docker")
    def test_signed_rehearsal(self):
        """WD-2 "Load the environment from local media."
        WD-3 "Deny external traffic and DNS while allowing loopback and Unix sockets."
        WD-5 "Prove tests exercised that build."
        WD-6 "Compare two clean rebuilds."
        WD-7 "Run a negative test with a required input removed and another with a changed digest."
        """
        self.check_signed_rehearsal("PSTACK_WORKSHOP", ORIGINAL, PILOT)

    @unittest.skipUnless(os.getenv("PSTACK_RENAMED_WORKSHOP_MEDIA"), "requires signed local media and Docker")
    def test_signed_renamed_rehearsal(self):
        self.check_signed_rehearsal("PSTACK_RENAMED_WORKSHOP", RENAMED, RENAMED_DIGEST)

    def check_signed_rehearsal(self, prefix, commit, digest):
        report = json.loads(subprocess.check_output([sys.executable, "-I", CLI, os.environ[prefix + "_MEDIA"],
                                                     os.environ[prefix + "_KEY"]]))
        self.assertEqual(report["pstack"], commit)
        env = report["environment"]
        self.assertEqual(env["platform"], "linux/amd64")
        self.assertEqual(env["network"], "none")
        self.assertTrue(env["dnsDenied"] and env["tcpDenied"])
        self.assertRegex(env["image"], r"^sha256:[a-f0-9]{64}$")
        first, second = report["builds"]
        self.assertEqual(first, second)
        self.assertEqual(first["sha256"], digest)
        self.assertGreater(first["bytes"], 0)
        self.assertEqual(first["isolation"], {"dnsDenied": True, "tcpDenied": True})
        self.assertEqual(first["trial"], "Packed Workshop listener, brief and Figma routes passed.")
        self.assertEqual(first["controls"], ["missing dependency rejected", "changed digest rejected"])


class WorkshopSource(unittest.TestCase):
    def test_only_reviewed_files_reach_the_build(self):
        """WD-4 "Repeat from scratch with the published Lavish tarball and prior editor output physically absent." """
        stage = runpy.run_path(str(CLI))["stage_source"]
        name = "source/source.tgz"
        manifest = {name: [0o644, hashlib.sha256(b"source").hexdigest()]}
        expected = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
        for extra in (None, "source/previous/editor.tgz", name, "source/link", "other/"):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "source.tar.gz"
                staged = Path(tmp) / "source.tar"
                with tarfile.open(source, "w:gz") as archive:
                    member = tarfile.TarInfo(name)
                    member.size = 6
                    member.mtime = 1234
                    archive.addfile(member, io.BytesIO(b"source"))
                    if extra:
                        other = tarfile.TarInfo(extra)
                        if extra == "source/link":
                            other.type = tarfile.SYMTYPE
                            other.linkname = name
                        elif extra.endswith("/"):
                            other.type = tarfile.DIRTYPE
                        archive.addfile(other)
                with patch.dict(stage.__globals__, SOURCE_MANIFEST=expected):
                    if extra:
                        with self.assertRaises(ValueError):
                            stage(source, staged)
                    else:
                        stage(source, staged)
                        with tarfile.open(staged) as archive:
                            self.assertEqual(archive.getnames(), [name])
                            self.assertEqual(archive.extractfile(name).read(), b"source")


class WorkshopBrowser(unittest.TestCase):
    def test_rejects_older_pilot_and_missing_or_changed_tools(self):
        from types import SimpleNamespace

        driver = runpy.run_path(str(CLI))
        tools = driver["BROWSER_TOOLS"]
        stage = driver["stage_browser"]
        with self.assertRaisesRegex(ValueError, "731"):
            stage([], None, None, 703)
        for tool in tools:
            for replacement in (None, "0" * 64):
                with self.subTest(tool=tool, replacement=replacement), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    inputs = root / "inputs"
                    inputs.mkdir()
                    entries = []
                    for name, digest in tools.items():
                        if name == tool and replacement is None:
                            continue
                        (root / name).touch()
                        entries.append(SimpleNamespace(name=name, sha256=replacement if name == tool else digest))
                    with self.assertRaisesRegex(ValueError, tool):
                        stage(entries, root, inputs, 731)

    def test_requires_models_replays_and_complete_browser_results(self):
        compare = runpy.run_path(str(CLI))["compare"]
        build = "\n".join(['{"dnsDenied":true,"tcpDenied":true}', RENAMED_DIGEST, "123",
                           "Packed Workshop listener, brief and Figma routes passed.",
                           "missing dependency rejected", "changed digest rejected"])
        models = ["Round", "Workshop", "Scoped", "Exchange", "DirectSpec", "Readback", "Lifecycle"]
        proof = [name + " 131 states generated, 50 distinct states found, 0 states left on queue." for name in models]
        proof += ["Browser replay passed Pick"] * 9 + ["Scoped replay passed Reframe"] * 8
        proof.append("Frame intake, discard, one review, no-op refresh and offline walkthrough passed.")
        for count in (30, 24, 18):
            proof.extend([f"ℹ pass {count}", "ℹ fail 0", "ℹ cancelled 0", "ℹ skipped 0", "ℹ todo 0"])
        complete = "\n".join([build, *proof])
        with patch.object(subprocess, "check_output", side_effect=[build, complete]) as docker:
            builds, report = compare("image", Path("/inputs"), RENAMED, RENAMED_DIGEST, browser=True)
        self.assertEqual(builds[0], builds[1])
        self.assertEqual(report["nodeTests"], [30, 24, 18])
        self.assertEqual(sum("npm test" in " ".join(call.args[0]) for call in docker.call_args_list), 1)
        for missing in (models[1], "Browser replay passed", "Scoped replay passed", "offline walkthrough",
                        "ℹ pass 18", "ℹ skipped 0", "ℹ fail 0", "changed digest rejected"):
            with self.subTest(missing=missing), patch.object(subprocess, "check_output",
                                                            side_effect=[build, complete.replace(missing, "")]):
                with self.assertRaises(ValueError):
                    compare("image", Path("/inputs"), RENAMED, RENAMED_DIGEST, browser=True)

    @unittest.skipUnless(os.getenv("PSTACK_BROWSER_MEDIA"), "requires signed Linux PR 731 media and Docker")
    def test_signed_browser_trial(self):
        result = subprocess.check_output([sys.executable, "-I", CLI, "--browser", os.environ["PSTACK_BROWSER_MEDIA"],
                                          os.environ["PSTACK_BROWSER_KEY"]])
        report = json.loads(result)
        self.assertEqual(report["pstack"], RENAMED)
        first, second = report["builds"]
        self.assertEqual(first, second)
        self.assertEqual(first["sha256"], RENAMED_DIGEST)
        self.assertEqual(report["browser"]["browserReplays"], 9)
        self.assertEqual(report["browser"]["scopedReplays"], 8)
        self.assertEqual(report["browser"]["nodeTests"], [30, 24, 18])
