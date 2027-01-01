import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/environment"
IMAGE = "sha256:" + "a" * 64
PACKAGES = b"bash\t1\n"
HOST = """
import os, pathlib, platform, socket, subprocess, sys
os.getuid = lambda: 1000
pathlib.Path.read_text = lambda path: "CapEff:\\t0\\n" if path.name == "status" else "header\\n"
platform.freedesktop_os_release = lambda: dict(ID="ubuntu", VERSION_ID=UBUNTU)
platform.machine = lambda: "x86_64"
platform.python_version = lambda: ".".join(map(str, PYTHON))
sys.version_info = PYTHON
def denied(*args, **kwargs):
    raise socket.gaierror("denied")
socket.getaddrinfo = socket.create_connection = denied
subprocess.check_output = lambda *args, **kwargs: "v26.13.1 147\\n"
subprocess.run = lambda *args, **kwargs: print("bash\\t1")
"""


def docker(ubuntu, python):
    """Stand in for Docker and run the probe on a simulated image."""
    execute = subprocess.check_output

    def check_output(command, **kwargs):
        if command[1] == "load":
            return f"Loaded image ID: {IMAGE}\n"
        probe, *arguments = command[command.index("-c") + 1:]
        host = f"UBUNTU, PYTHON = {ubuntu!r}, {python!r}\n" + HOST
        return execute([sys.executable, "-I", "-c", host + probe, *arguments], stderr=subprocess.PIPE)

    return patch.object(subprocess, "check_output", check_output)


def write_media(directory):
    directory.mkdir(exist_ok=True)
    hashes = {}
    for name in ("linux-image.tar", "Dockerfile", "packages.tsv"):
        (directory / name).write_bytes(PACKAGES)
        hashes[name] = hashlib.sha256(PACKAGES).hexdigest()
    (directory / "receipt.json").write_text(json.dumps({"image": IMAGE, "sha256": hashes}))


class RecoveryImages(unittest.TestCase):
    def test_only_the_opt_in_accepts_the_older_release(self):
        exercise = runpy.run_path(str(CLI))["exercise"]
        with tempfile.TemporaryDirectory() as scratch:
            media = Path(scratch)
            write_media(media)
            for ubuntu, python, options, accepted in (
                    ("26.04", (3, 14, 0), {}, True),
                    ("26.04", (3, 14, 0), {"recovery": True}, True),
                    ("24.04", (3, 12, 3), {}, False),
                    ("24.04", (3, 12, 3), {"recovery": True}, True),
                    ("26.04", (3, 12, 3), {"recovery": True}, False),
                    ("22.04", (3, 12, 3), {"recovery": True}, False)):
                with self.subTest(ubuntu=ubuntu, python=python, options=options), docker(ubuntu, python):
                    if accepted:
                        self.assertEqual(exercise(media, **options)["ubuntu"], ubuntu)
                    else:
                        with self.assertRaises(subprocess.CalledProcessError):
                            exercise(media, **options)

    def test_rehearsals_accept_the_older_release(self):
        load = runpy.run_path
        for name, commit, number, built in (
                ("gate-rehearsal", "884b44ae4e5d640855115e695a2c9018df8f17b4", 701, []),
                ("workshop-rehearsal", "5e6451bca2f03aeb6fa909f2fc6becb7b5ad3798", 703, ([], None))):
            rehearse = load(str(ROOT / "tools" / name))["rehearse"]

            def verify_objects(media, entries, restored):
                selection = {"pull_request": {"number": number}, "repositories": {"pstack": {"commit": commit}}}
                (restored / "selection.json").write_text(json.dumps(selection))
                for file in ("go1.25.0.linux-amd64.tar.gz", "pstack.bundle", "no-mistakes.tar.gz"):
                    (restored / file).write_bytes(b"input")
                write_media(restored / "linux")

            restore = dict(authenticated_inventory=Mock(), verify_objects=verify_objects)
            stubs = dict(compare=Mock(return_value=built), GO_SHA256=hashlib.sha256(b"input").hexdigest(),
                         stage_modules=Mock(), stage_runtime=Mock(), stage_source=Mock())
            with (self.subTest(rehearsal=name), tempfile.TemporaryDirectory() as scratch,
                  docker("24.04", (3, 12, 3)),
                  patch.object(runpy, "run_path",
                               lambda path: restore if Path(path).name == "restore" else load(path)),
                  patch.dict(rehearse.__globals__, stubs)):
                self.assertEqual(rehearse(None, None, Path(scratch))["environment"]["ubuntu"], "24.04")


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
