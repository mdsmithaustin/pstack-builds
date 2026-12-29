import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "tools/gatekeeper-contract"
CONTRACT = {
    "schema": 1, "version": "0.1.0", "go": "1.25.0", "revision": "91d52d7b96068808cfc2f49c872b81957028a3fc",
    "source": {"name": "no-mistakes-91d52d7b.tar.gz",
               "sha256": "b7c7215c84ec4c57c25b4d660bc11a8808eacebd85b8268a505116203894611d"},
    "patch": {"name": "anyharness.patch",
              "sha256": "e3ff70a7b2a22ed1e162ad214b686944add4f139b1e9d5ff8deb85ed21e57ccf"},
    "targets": {
        "darwin-arm64": {
            "key": "f7a0022e15820ca6aa090d15", "source_key": "f7a0022e15820ca6aa090d15",
            "binary": {"name": "pstack-gatekeeper-darwin-arm64",
                       "sha256": "0708c8dcab2b25ab116d14100867db6736a34fa8caedbacab190f1761a0a311c"},
            "notices": {"name": "pstack-gatekeeper-darwin-arm64-notices.txt",
                        "sha256": "7110e7768fa795707e6b731359d1835aad930ea9ffeb1d851efed75c61d5332c"},
        },
        "linux-amd64": {
            "key": "4f75e91a893e1cd2e907b240", "source_key": "cf16f43d27d3e0ca97d10fe2",
            "binary": {"name": "pstack-gatekeeper-linux-amd64",
                       "sha256": "e9041610f8d23a351fc2618f2a7af078c9490bc40c5274caaffb17494dd5b5c9"},
            "notices": {"name": "pstack-gatekeeper-linux-amd64-notices.txt",
                        "sha256": "c217041ae6380b469597effe8d641b1d9149c698d6e00884fcc7d726345bbc8e"},
        },
    },
}
RELEASES = ("PSTACK_GATEKEEPER_MAC_RELEASE", "PSTACK_GATEKEEPER_LINUX_RELEASE")


def assemble(output, mac, linux):
    return subprocess.run([sys.executable, "-I", CLI, output, "--darwin-arm64", mac, "--linux-amd64", linux],
                          capture_output=True, text=True)


class GatekeeperContract(unittest.TestCase):
    def test_manifest_names_every_pinned_input(self):
        """Builds: "Publish the complete Gatekeeper build inputs and release metadata under one independently
        versioned contract.\""""
        self.assertEqual(runpy.run_path(str(CLI))["manifest"](), CONTRACT)

    def test_changed_source_leaves_no_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("mac", "linux"):
                (root / name).mkdir()
                (root / name / "no-mistakes-91d52d7b.tar.gz").write_bytes(b"changed")
            result = assemble(root / "contract", root / "mac", root / "linux")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("SHA-256 mismatch: no-mistakes-91d52d7b.tar.gz", result.stderr)
            self.assertEqual(sorted(path.name for path in root.iterdir()), ["linux", "mac"])

    def test_existing_destination_survives(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "contract"
            output.mkdir()
            (output / "kept").write_text("kept\n")
            result = assemble(output, output, output)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Use a fresh output directory", result.stderr)
            self.assertEqual([path.name for path in output.iterdir()], ["kept"])


@unittest.skipUnless(all(map(os.getenv, RELEASES)), "requires the verified Mac and Linux release directories")
class GatekeeperContractAssets(unittest.TestCase):
    def setUp(self):
        self.mac, self.linux = (Path(os.environ[name]) for name in RELEASES)

    def test_contract_carries_verified_assets(self):
        """Builds: "Publish the complete Gatekeeper build inputs and release metadata under one independently
        versioned contract." Agreement: "Carry third-party notices with installed releases.\""""
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "contract"
            result = assemble(output, self.mac, self.linux)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((output / "gatekeeper.json").read_text(),
                             json.dumps(CONTRACT, indent=2, sort_keys=True) + "\n")
            assets = {CONTRACT["source"]["name"]: CONTRACT["source"]["sha256"],
                      CONTRACT["patch"]["name"]: CONTRACT["patch"]["sha256"]}
            for target in CONTRACT["targets"].values():
                assets.update({target[part]["name"]: target[part]["sha256"] for part in ("binary", "notices")})
            self.assertEqual(sorted(path.name for path in output.iterdir()), sorted([*assets, "gatekeeper.json"]))
            for name, digest in assets.items():
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest, name)

    def test_swapped_notices_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "linux").mkdir()
            for name in ("no-mistakes-91d52d7b.tar.gz", "pstack-gatekeeper-linux-amd64"):
                (root / "linux" / name).symlink_to(self.linux / name)
            (root / "linux/pstack-gatekeeper-notices.txt").symlink_to(self.mac / "pstack-gatekeeper-notices.txt")
            result = assemble(root / "contract", self.mac, root / "linux")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("SHA-256 mismatch: pstack-gatekeeper-linux-amd64-notices.txt", result.stderr)
            self.assertFalse((root / "contract").exists())
