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

CLI = Path(__file__).resolve().parents[1] / "tools/workshop-release"


class WorkshopRelease(unittest.TestCase):
    def test_source_bundle_keeps_only_original_source_license_and_store_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "store/v11"
            store.mkdir(parents=True)
            (store / "index.db").write_bytes(b"index")
            (store / "unrelated").write_bytes(b"unrelated")
            with tarfile.open(root / "source.tgz", "w:gz") as archive:
                license_file = tarfile.TarInfo("lavish-axi-abc/LICENSE")
                license_file.size = 7
                archive.addfile(license_file, io.BytesIO(b"license"))
            bundle = root / "source.tar.gz"
            runpy.run_path(str(CLI))["bundle_source"](root, "abc", bundle)
            with tarfile.open(bundle) as archive:
                self.assertEqual(archive.getnames(), ["LICENSE", "source.tgz", "index.db"])
                self.assertEqual(archive.extractfile("LICENSE").read(), b"license")
                self.assertEqual(archive.extractfile("index.db").read(), b"index")
                self.assertEqual(archive.extractfile("source.tgz").read(), (root / "source.tgz").read_bytes())

    @unittest.skipUnless(os.getenv("PSTACK_RELEASE_INPUTS"), "requires Apple silicon and staged inputs")
    def test_release_from_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            subprocess.run([sys.executable, "-I", CLI, os.environ["PSTACK_REPO"], output,
                            "--inputs", os.environ["PSTACK_RELEASE_INPUTS"]], check=True)
            report = json.loads((output / "release.json").read_bytes())
            self.assertEqual(report["tag"], "workshop-macos-arm64-f031207a2")
            for name, digest in {
                "pstack-workshop-darwin-arm64.tar.gz": "998d3ecdf765a96a827eea347281b393c8c961abcbbb672cb77b53c6d454bfc6",
                "workshop-source-952b8086.tar.gz": "c744cfc803aa174103081d4c048d04fda92a8add3207517d5fcf78ff3ef9fab9",
            }.items():
                asset = output / name
                self.assertEqual(hashlib.sha256(asset.read_bytes()).hexdigest(), digest)
                self.assertEqual(report["assets"][name], {"sha256": digest, "bytes": asset.stat().st_size})
