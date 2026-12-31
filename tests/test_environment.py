import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/environment"


class LinuxMedia(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("PSTACK_TEST_LINUX_MEDIA") == "1", "requires online Docker build")
    def test_round_trip(self):
        """LM-1 "Save a loadable Linux image including its layers, with a pinned build definition."
        LM-2 "Load the environment from local media."
        LM-3 "Record the isolation settings and a failed external connectivity check."
        """
        with tempfile.TemporaryDirectory() as scratch:
            media = Path(scratch) / "media"
            receipt = json.loads(subprocess.check_output([CLI, "collect", media]))
            self.assertEqual((media / "Dockerfile").read_bytes(), (ROOT / "tools/workshop/Dockerfile").read_bytes())
            self.assertIn("libnss3:amd64\t", (media / "packages.tsv").read_text())
            with tarfile.open(media / "linux-image.tar") as archive:
                source = archive.extractfile("manifest.json")
                if source is None:
                    self.fail("Missing archive manifest")
                manifest, = json.load(source)
                self.assertFalse(manifest["RepoTags"])
                self.assertTrue(manifest["Layers"])
                for layer in manifest["Layers"]:
                    self.assertGreater(archive.getmember(layer).size, 0)
            report = json.loads(subprocess.check_output([CLI, "exercise", media]))
            self.assertEqual(report["image"], receipt["image"])
            self.assertEqual(report["platform"], "linux/amd64")
            self.assertEqual(report["ubuntu"], "26.04")
            self.assertRegex(report["python"], r"^3\.14\.")
            self.assertEqual(report["node"], "26.13.1")
            self.assertEqual(report["abi"], 147)
            self.assertEqual(report["network"], "none")
            self.assertEqual(report["capDrop"], "ALL")
            self.assertNotEqual(report["uid"], 0)
            self.assertTrue(report["dnsDenied"])
            self.assertTrue(report["tcpDenied"])

    def test_missing_or_changed_archive(self):
        """LM-4 "Run a negative test with a required input removed and another with a changed digest."
        """
        with tempfile.TemporaryDirectory() as scratch:
            media = Path(scratch)
            docker = media / "docker"
            docker.write_text('#!/bin/sh\necho called > "$0.called"\n')
            docker.chmod(0o700)
            names = ["linux-image.tar", "Dockerfile", "packages.tsv"]
            hashes = {name: hashlib.sha256(b"expected").hexdigest() for name in names}
            (media / "receipt.json").write_text(json.dumps({"image": "sha256:" + "a" * 64, "sha256": hashes}))
            for name in names[1:]:
                (media / name).write_bytes(b"expected")
            for content in (None, b"modified", b"expected"):
                with self.subTest(content=content):
                    if content:
                        (media / "linux-image.tar").write_bytes(content)
                    result = subprocess.run([CLI, "exercise", media], capture_output=True,
                                            env=dict(os.environ, PATH=f"{scratch}:{os.environ['PATH']}"))
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual((media / "docker.called").exists(), content == b"expected")
