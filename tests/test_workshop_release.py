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
import types
import unittest

CLI = Path(__file__).resolve().parents[1] / "tools/workshop-release"
LINUX_RUNTIME = "d66c80bbea99e4ff502f2e6d11b45a82fc63a78ff0ade7396d17ce987d35d3b1"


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
            subprocess.run([sys.executable, "-I", CLI, CLI.parents[1], output,
                            "--inputs", os.environ["PSTACK_RELEASE_INPUTS"]], check=True)
            report = json.loads((output / "release.json").read_bytes())
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=CLI.parents[1], text=True).strip()
            self.assertEqual(report["builds"], revision)
            self.assertEqual(report["tag"], "workshop-macos-arm64-" + revision[:9])
            for name, digest in {
                "pstack-workshop-darwin-arm64.tar.gz": "03665a354a8ce880deec7a5a7de17984e57214f1e1c3ea7135265d3785394b48",
                "workshop-source-952b8086.tar.gz": "c744cfc803aa174103081d4c048d04fda92a8add3207517d5fcf78ff3ef9fab9",
            }.items():
                asset = output / name
                self.assertEqual(hashlib.sha256(asset.read_bytes()).hexdigest(), digest)
                self.assertEqual(report["assets"][name], {"sha256": digest, "bytes": asset.stat().st_size})

    def test_fetch_writes_an_inputs_directory_without_the_published_editor(self):
        """LW-1 "Agreed. Proceed on autopilot with Linux Workshop through pstack-builds." """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / "bundle.tar.gz"
            with tarfile.open(bundle, "w:gz") as archive:
                for name, data in (("source.tgz", b"source"), ("index.db", b"index")):
                    entry = tarfile.TarInfo(name)
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
            registry = "https://registry.npmjs.org"
            downloads = []

            def download(work, env, url, path):
                downloads.append(url)
                path.write_bytes(url.encode())

            def run(cwd, env, *args):
                store = Path(args[-1])
                (store / "v11/projects").mkdir(parents=True)
                (store / "v11/files").mkdir()

            recipe = types.SimpleNamespace(
                REGISTRY=registry, PNPM="pnpm.tgz", LAVISH="lavish.tgz", REVISION="abc", WORKSHOP=root,
                download=download, run=run, source_inputs=lambda source, work: (root, "pnpm.cjs"),
                toolchain=lambda work, env: {}, sha256=lambda path: "", files=lambda store: {},
                write_json=lambda path, record: path.write_text(json.dumps(record)),
                require_sha256=lambda path, digest: None, verify_integrity=lambda path, integrity: None,
                locked_tarballs=lambda folders: {"editor.tgz": (f"{registry}/lavish-axi/-/lavish.tgz", ""),
                                                 "zod.tgz": (f"{registry}/zod/-/zod.tgz", "")},
            )
            fetch = runpy.run_path(str(CLI))["fetch_inputs"]
            source, reference = fetch(recipe, bundle, root, {}, root / "inputs", "store")
            self.assertEqual((source, reference), (root / "inputs/source", root / "inputs/reference"))
            self.assertEqual((source / "source.tgz").read_bytes(), b"source")
            self.assertEqual((source / "store/v11/index.db").read_bytes(), b"index")
            self.assertFalse((source / "store/v11/projects").exists())
            self.assertEqual(sorted(p.name for p in reference.iterdir()), ["zod.tgz"])
            self.assertNotIn(f"{registry}/lavish-axi/-/lavish.tgz", downloads)

    def test_fetch_requires_a_source_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-I", CLI, directory, Path(directory) / "out", "--inputs",
                                     directory, "--fetch"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--fetch requires --source", result.stderr)
            self.assertFalse((Path(directory) / "out").exists())

    @unittest.skipUnless(os.getenv("PSTACK_LINUX_RELEASE_INPUTS"), "requires Ubuntu x86-64 without network and staged inputs")
    def test_linux_release_from_staging(self):
        """LW-1 "Agreed. Proceed on autopilot with Linux Workshop through pstack-builds." """
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            subprocess.run([sys.executable, "-I", CLI, CLI.parents[1], output,
                            "--inputs", os.environ["PSTACK_LINUX_RELEASE_INPUTS"]], check=True)
            report = json.loads((output / "release.json").read_bytes())
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=CLI.parents[1], text=True).strip()
            self.assertEqual(report["builds"], revision)
            self.assertEqual(report["tag"], "workshop-linux-x64-" + revision[:9])
            for name, digest in {
                "pstack-workshop-linux-x64.tar.gz": LINUX_RUNTIME,
                "workshop-source-linux-x64-952b8086.tar.gz": "078a2da07bc02f659d235348be00dfb50a24abb8ce2906949ce051366b5f480a",
            }.items():
                asset = output / name
                self.assertEqual(hashlib.sha256(asset.read_bytes()).hexdigest(), digest)
                self.assertEqual(report["assets"][name], {"sha256": digest, "bytes": asset.stat().st_size})
            with tarfile.open(output / "pstack-workshop-linux-x64.tar.gz") as archive:
                readme = archive.extractfile("pstack-workshop/README.md").read().decode()
                build = json.load(archive.extractfile("pstack-workshop/editor-build.json"))
            self.assertIn("Ubuntu 24.04 x86-64", readme)
            self.assertNotIn("Mac", readme)
            self.assertEqual((build["toolchain"]["os"], build["toolchain"]["arch"]), ("linux", "x64"))
            self.assertEqual(build["os_baseline"], "Ubuntu 24.04.5 LTS")
            self.assertNotIn("host", build)

    def test_fetch_requires_a_source_bundle_on_any_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            run = "import runpy, sys; sys.platform = 'sunos5'; sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')"
            result = subprocess.run([sys.executable, "-I", "-c", run, CLI, directory, Path(directory) / "out",
                                     "--inputs", directory, "--fetch"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--fetch requires --source", result.stderr)

    @unittest.skipUnless(os.getenv("PSTACK_LINUX_RELEASE_INPUTS"), "requires Ubuntu x86-64 without network and staged inputs")
    def test_linux_release_ignores_the_caller_git_environment(self):
        """LW-1 "Agreed. Proceed on autopilot with Linux Workshop through pstack-builds." """
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            index = Path(directory) / "unrelated-index"
            index.write_bytes(b"")
            subprocess.run([sys.executable, "-I", CLI, CLI.parents[1], output,
                            "--inputs", os.environ["PSTACK_LINUX_RELEASE_INPUTS"]],
                           check=True, env={**os.environ, "GIT_INDEX_FILE": str(index)})
            self.assertEqual(hashlib.sha256((output / "pstack-workshop-linux-x64.tar.gz").read_bytes()).hexdigest(),
                             LINUX_RUNTIME)
