import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[1] / "tools/gatekeeper-release"
PATCH = CLI.parent / "gatekeeper/anyharness.patch"
SOURCE_SHA256 = "b7c7215c84ec4c57c25b4d660bc11a8808eacebd85b8268a505116203894611d"
RELEASES = {
    "darwin": {
        "tag": "gatekeeper-macos-arm64-f640bc52f", "build_key": "f7a0022e15820ca6aa090d15",
        "pstack": "f640bc52f3cbae02c189fe15e5dcdd5757a66551",
        "assets": {
            "pstack-gatekeeper-darwin-arm64": "0708c8dcab2b25ab116d14100867db6736a34fa8caedbacab190f1761a0a311c",
            "pstack-gatekeeper-notices.txt": "7110e7768fa795707e6b731359d1835aad930ea9ffeb1d851efed75c61d5332c",
        },
    },
    "linux": {
        "tag": "gatekeeper-v0.1.0-linux-amd64", "build_key": "4f75e91a893e1cd2e907b240",
        "assets": {
            "pstack-gatekeeper-linux-amd64": "e9041610f8d23a351fc2618f2a7af078c9490bc40c5274caaffb17494dd5b5c9",
            "pstack-gatekeeper-notices.txt": "c217041ae6380b469597effe8d641b1d9149c698d6e00884fcc7d726345bbc8e",
        },
    },
}


def key(prefix):
    return hashlib.sha256(f"{prefix} {SOURCE_SHA256}".encode() + PATCH.read_bytes()).hexdigest()[:24]


class GatekeeperEngine(unittest.TestCase):
    def setUp(self):
        self.tool = runpy.run_path(str(CLI))

    def test_owned_patch_reproduces_the_published_mac_key(self):
        """GK-2: "Move engine build ownership into `pstack-builds`, eliminating its dependency on a PStack checkout."

        The published key is the wrapper's digest of the platform, the source and the patch,
        so only the exact patch gives it."""
        self.assertEqual(key("Darwin arm64"), RELEASES["darwin"]["build_key"])

    def test_linux_key_covers_build_inputs_and_differs_from_local_builds(self):
        """GK-4: "Ship Linux x86-64 Gatekeeper through that corrected build process.\""""
        release = RELEASES["linux"]
        self.assertEqual(key(f"{release['tag']} go1.25.0 CGO_ENABLED=0"), release["build_key"])
        self.assertNotEqual(key("Linux x86_64"), release["build_key"])

    def run_release(self, host, source=b"changed"):
        def run(command, **options):
            stdout = "\n".join(host) + "\n" if command[:2] == ["go", "env"] else ""
            return subprocess.CompletedProcess(command, 0, stdout=stdout)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source.tar.gz").write_bytes(source)
            (root / "work").mkdir()
            (root / "stage").mkdir()
            args = type("Args", (), dict(source=root / "source.tar.gz", proxy=None, output=root / "release"))
            with patch.object(subprocess, "run", side_effect=run), patch("shutil.which", return_value="/go/bin/go"):
                try:
                    self.tool["release"](args, root / "work", root / "stage")
                finally:
                    self.assertFalse((root / "release").exists())

    def test_linux_changed_source_stops_before_build(self):
        """GK-4: "Ship Linux x86-64 Gatekeeper through that corrected build process.\""""
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: no-mistakes-91d52d7b.tar.gz"):
            self.run_release(["go1.25.0", "linux", "amd64", "/goroot"])

    def test_other_toolchains_are_refused(self):
        """The start commit exits with "Install native go1.25.0 for darwin/arm64" on any other toolchain."""
        for host in (["go1.25.1", "linux", "amd64", "/goroot"], ["go1.25.0", "linux", "arm64", "/goroot"],
                     ["go1.25.0", "darwin", "amd64", "/goroot"]):
            with self.subTest(host=host), self.assertRaisesRegex(SystemExit, "Install native go1.25.0"):
                self.run_release(host)

    def test_existing_destination_survives(self):
        """GATEKEEPER-RELEASE.md at the start commit: "The builder leaves existing destinations intact.\""""
        with tempfile.TemporaryDirectory() as directory:
            staged, output = Path(directory) / "staged", Path(directory) / "output"
            staged.mkdir()
            output.mkdir()
            (output / "kept").write_text("kept\n")
            with self.assertRaises(FileExistsError):
                self.tool["rename_exclusive"](staged, output)
            self.assertEqual((output / "kept").read_text(), "kept\n")
            self.assertTrue(staged.is_dir())

    @unittest.skipUnless(os.getenv("PSTACK_GATEKEEPER_SOURCE"), "requires Go 1.25.0 and the source")
    def test_release_without_pstack_checkout(self):
        """GK-2: "Move engine build ownership into `pstack-builds`, eliminating its dependency on a PStack checkout."
        GK-3: "Reproduce the existing Mac executable byte for byte."
        GK-4: "Ship Linux x86-64 Gatekeeper through that corrected build process."
        GK-9: "Release naming — Give future Gatekeeper releases their own versions, independent of PStack skill commits.\""""
        expected = RELEASES[sys.platform]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            proxy = ["--proxy", os.environ["PSTACK_GATEKEEPER_PROXY"]] if os.getenv("PSTACK_GATEKEEPER_PROXY") else []
            subprocess.run([sys.executable, "-I", CLI, output, "--source", os.environ["PSTACK_GATEKEEPER_SOURCE"],
                            *proxy], check=True)
            report = json.loads((output / "release.json").read_bytes())
            assets = {"no-mistakes-91d52d7b.tar.gz": SOURCE_SHA256, **expected["assets"]}
            self.assertEqual(report, {
                "revision": "91d52d7b96068808cfc2f49c872b81957028a3fc", "go": "go1.25.0",
                **{name: value for name, value in expected.items() if name != "assets"},
                "assets": {name: {"sha256": digest, "bytes": (output / name).stat().st_size}
                           for name, digest in assets.items()},
            })
            for name, digest in assets.items():
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest)
            self.assertEqual(sorted(path.name for path in output.iterdir()), sorted([*assets, "release.json"]))
            build = subprocess.run(["go", "version", "-m", output / next(iter(expected["assets"]))],
                                   check=True, capture_output=True, text=True).stdout
            self.assertIn("\tbuild\tCGO_ENABLED=" + ("0" if sys.platform == "linux" else "1"), build)
