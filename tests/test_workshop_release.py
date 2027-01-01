import hashlib
import io
import json
import os
from pathlib import Path
import platform
import runpy
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest

CLI = Path(__file__).resolve().parents[1] / "tools/workshop-release"
LINUX = {
    "x86_64": dict(name="linux-x64", system="Ubuntu 26.04 x86-64", arch="x64",
                   runtime="72dc377577f99ce682fd6ebb022cee449e548e847e544f68903450081a6f7786",
                   source="ca5b23bd9844e17d53701819240da68260b383f340684cb3930f3a63c3cad6f2"),
    "aarch64": dict(name="linux-arm64", system="Ubuntu 26.04 ARM64", arch="arm64",
                    runtime="2843f7dbe6b7214a3d4b8bc3d06cfaa80fcec238cec2b55904ce93ef13f6368b",
                    source="74a34e0bd253fb66195170c69ee153510b9efd0db2cc015eeaa4cc08b63430b8"),
}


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
                "pstack-workshop-darwin-arm64.tar.gz": "08b831dcc9fe43e9ec04e4c43215e96b293a41805d95e8d2cab04d021ca9547c",
                "workshop-source-f1929ced.tar.gz": "a7655edcfa229075e672ffd19571f47054c66646a9037970832e6f8f6cad1114",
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

    def test_candidate_names_the_new_source_and_is_not_tagged_as_a_release(self):
        """Matt: "say exactly what has to run where ... to produce the archives and digests\""""
        tool = runpy.run_path(str(CLI))
        for platform_key, name in ((("darwin", "arm64"), "workshop-source-f1929ced.tar.gz"),
                                   (("linux", "x86_64"), "workshop-source-linux-x64-f1929ced.tar.gz"),
                                   (("linux", "aarch64"), "workshop-source-linux-arm64-f1929ced.tar.gz")):
            with self.subTest(platform_key):
                target = tool["TARGETS"][platform_key]
                fresh = tool["candidate"](target, "f1929ced9c2112055661ae12619644a6ea25d332", "store digest")
                self.assertEqual(fresh, {**target, "source": name, "store": "store digest",
                                         "prefix": "candidate-" + target["prefix"]})

    def test_candidate_requires_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-I", CLI, directory, Path(directory) / "out", "--source",
                                     directory, "--candidate"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--candidate requires --inputs", result.stderr)

    def test_fetch_requires_a_source_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-I", CLI, directory, Path(directory) / "out", "--inputs",
                                     directory, "--fetch"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--fetch requires --source", result.stderr)
            self.assertFalse((Path(directory) / "out").exists())

    @unittest.skipUnless(os.getenv("PSTACK_LINUX_RELEASE_INPUTS"), "requires Ubuntu x86-64 or ARM64 without network and staged inputs")
    def test_linux_release_from_staging(self):
        """LW-1 "Agreed. Proceed on autopilot with Linux Workshop through pstack-builds." """
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            subprocess.run([sys.executable, "-I", CLI, CLI.parents[1], output,
                            "--inputs", os.environ["PSTACK_LINUX_RELEASE_INPUTS"]], check=True)
            report = json.loads((output / "release.json").read_bytes())
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=CLI.parents[1], text=True).strip()
            self.assertEqual(report["builds"], revision)
            linux = LINUX[platform.machine()]
            self.assertEqual(report["tag"], f"workshop-{linux['name']}-" + revision[:9])
            runtime = f"pstack-workshop-{linux['name']}.tar.gz"
            for name, digest in {
                runtime: linux["runtime"],
                f"workshop-source-{linux['name']}-f1929ced.tar.gz": linux["source"],
            }.items():
                asset = output / name
                self.assertEqual(hashlib.sha256(asset.read_bytes()).hexdigest(), digest)
                self.assertEqual(report["assets"][name], {"sha256": digest, "bytes": asset.stat().st_size})
            with tarfile.open(output / runtime) as archive:
                readme = archive.extractfile("pstack-workshop/README.md").read().decode()
                build = json.load(archive.extractfile("pstack-workshop/editor-build.json"))
            self.assertIn(linux["system"], readme)
            self.assertNotIn("Mac", readme)
            self.assertEqual((build["toolchain"]["os"], build["toolchain"]["arch"]), ("linux", linux["arch"]))
            self.assertEqual(build["os_baseline"], "Ubuntu 26.04.1 LTS")
            self.assertNotIn("host", build)

    def test_each_linux_target_ships_its_own_pins_and_readme(self):
        targets = runpy.run_path(str(CLI))["TARGETS"]
        for machine, linux in LINUX.items():
            with self.subTest(machine):
                target = targets[("linux", machine)]
                self.assertEqual((target["runtime"], target["sha256"], target["source"], target["bundle_sha256"]),
                                 (f"pstack-workshop-{linux['name']}.tar.gz", linux["runtime"],
                                  f"workshop-source-{linux['name']}-f1929ced.tar.gz", linux["source"]))
                readme = (CLI.parent / target["readme"]).read_text()
                self.assertIn(linux["system"], readme)
                for other in LINUX.values():
                    if other is not linux:
                        self.assertNotIn(other["system"], readme)

    def test_fetch_requires_a_source_bundle_on_any_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            run = "import runpy, sys; sys.platform = 'sunos5'; sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')"
            result = subprocess.run([sys.executable, "-I", "-c", run, CLI, directory, Path(directory) / "out",
                                     "--inputs", directory, "--fetch"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--fetch requires --source", result.stderr)

    @unittest.skipUnless(os.getenv("PSTACK_LINUX_RELEASE_INPUTS"), "requires Ubuntu x86-64 or ARM64 without network and staged inputs")
    def test_linux_release_ignores_the_caller_git_environment(self):
        """LW-1 "Agreed. Proceed on autopilot with Linux Workshop through pstack-builds." """
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            index = Path(directory) / "unrelated-index"
            index.write_bytes(b"")
            subprocess.run([sys.executable, "-I", CLI, CLI.parents[1], output,
                            "--inputs", os.environ["PSTACK_LINUX_RELEASE_INPUTS"]],
                           check=True, env={**os.environ, "GIT_INDEX_FILE": str(index)})
            linux = LINUX[platform.machine()]
            self.assertEqual(hashlib.sha256((output / f"pstack-workshop-{linux['name']}.tar.gz").read_bytes()).hexdigest(),
                             linux["runtime"])
