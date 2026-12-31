import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
RELEASE = TOOLS / "gatekeeper-release"
CONTRACT = TOOLS / "gatekeeper-contract"
PACKAGES = ["cmd/no-mistakes", "internal/git", "internal/agent", "internal/config", "internal/cli",
            "internal/daemon", "internal/db", "internal/pipeline/steps"]
NAMES = ("darwin-arm64", "linux-amd64", "linux-arm64")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class Arm64Build(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tool = runpy.run_path(str(RELEASE))
        tree = self.root / "tree" / ("no-mistakes-" + self.tool["REVISION"])
        tree.mkdir(parents=True)
        (tree / "LICENSE").write_text("upstream mit\n")
        self.source = self.root / "source.tar.gz"
        with tarfile.open(self.source, "w:gz") as bundle:
            bundle.add(tree, tree.name)
        self.tool["release"].__globals__["SOURCE_SHA256"] = sha256(self.source.read_bytes())
        (self.root / "goroot").mkdir()
        (self.root / "goroot/LICENSE").write_text("go bsd\n")
        self.patch = b"amended patch\n"
        self.commands = []

    def run_release(self, pins, name="release"):
        def run(command, **options):
            self.commands.append((command, options.get("env", {})))
            stdout = ""
            if command[:2] == ["go", "env"]:
                stdout = f"go1.25.0\nlinux\narm64\n{self.root / 'goroot'}\n"
            elif command[:2] == ["go", "test"]:
                stdout = "".join(json.dumps(dict(Action="pass", Test="TestPstack",
                                                 Package="github.com/kunchenguid/no-mistakes/" + package)) + "\n"
                                 for package in PACKAGES)
            elif command[:2] == ["go", "build"]:
                Path(command[command.index("-o") + 1]).write_bytes(b"arm64 engine " + self.patch)
            return subprocess.CompletedProcess(command, 0, stdout=stdout)

        work, stage, output = self.root / f"{name}-work", self.root / f"{name}-stage", self.root / name
        work.mkdir()
        stage.mkdir()
        args = type("Args", (), dict(source=self.source, proxy=None, output=output))
        with patch.object(subprocess, "run", side_effect=run), patch("shutil.which", return_value="/go/bin/go"):
            self.tool["release"](args, work, stage, pins)
        return output

    def candidate(self, platform):
        return self.tool["next_target"](platform, "0.1.1", self.patch), self.patch

    def reviewed(self, binary, notices, names=NAMES):
        targets = {tuple(name.split("-")): dict(self.tool["next_target"](tuple(name.split("-")), "0.1.1", self.patch),
                                                sha256=binary, notices_sha256=notices)
                   for name in names}
        return self.tool["reviewed"](self.tool["manifest"](self.patch, "0.1.1", targets), self.patch)

    def test_linux_arm64_candidate_selects_its_own_target(self):
        """GA-2: "Architecture-specific build and verification jobs.\""""
        output = self.run_release(self.candidate)
        key = self.tool["next_target"](("linux", "arm64"), "0.1.1", self.patch)["key"]
        self.assertNotEqual(key, self.tool["next_target"](("linux", "amd64"), "0.1.1", self.patch)["key"])
        tests = next(command for command, env in self.commands if command[:2] == ["go", "test"])
        self.assertEqual(tests[-len(PACKAGES):], ["./" + package for package in PACKAGES])
        build, env = next((command, env) for command, env in self.commands if command[:2] == ["go", "build"])
        self.assertIn(f"-X github.com/kunchenguid/no-mistakes/internal/ipc.PstackBuild={key}", build)
        self.assertEqual(env["CGO_ENABLED"], "0")
        names = ("pstack-gatekeeper-linux-arm64", "pstack-gatekeeper-notices.txt", "no-mistakes-91d52d7b.tar.gz")
        self.assertEqual(json.loads((output / "release.json").read_bytes()), {
            "tag": "gatekeeper-v0.1.1-linux-arm64", "revision": self.tool["REVISION"], "build_key": key,
            "go": "go1.25.0",
            "assets": {name: {"sha256": sha256((output / name).read_bytes()), "bytes": (output / name).stat().st_size}
                       for name in names},
        })

    def test_linux_arm64_rebuild_must_match_its_reviewed_digests(self):
        """GA-2: "Architecture-specific build and verification jobs.\""""
        first = json.loads((self.run_release(self.candidate) / "release.json").read_bytes())["assets"]
        binary = first["pstack-gatekeeper-linux-arm64"]["sha256"]
        notices = first["pstack-gatekeeper-notices.txt"]["sha256"]
        again = self.run_release(self.reviewed(binary, notices), "again")
        self.assertEqual(json.loads((again / "release.json").read_bytes())["assets"], first)
        for name, pins, asset in (("binary", self.reviewed("0" * 64, notices), "pstack-gatekeeper-linux-arm64"),
                                  ("notices", self.reviewed(binary, "0" * 64), "pstack-gatekeeper-notices.txt")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, f"SHA-256 mismatch: {asset}"):
                self.run_release(pins, name)
            self.assertFalse((self.root / name).exists())
        with self.assertRaisesRegex(SystemExit, "The reviewed contract has no linux-arm64 target"):
            self.run_release(self.reviewed(binary, notices, NAMES[:2]), "two")
        self.assertFalse((self.root / "two").exists())

    def test_linux_arm64_source_key_names_aarch64(self):
        """GA-2: "Architecture-specific build and verification jobs.\""""
        source = self.tool["release"].__globals__["SOURCE_SHA256"]
        expected = sha256(f"Linux aarch64 {source}".encode() + self.patch)[:24]
        targets = {tuple(name.split("-")): dict(self.tool["next_target"](tuple(name.split("-")), "0.1.1", self.patch),
                                                sha256="0" * 64, notices_sha256="1" * 64) for name in NAMES}
        contract = self.tool["manifest"](self.patch, "0.1.1", targets)
        self.assertEqual(contract["targets"]["linux-arm64"]["source_key"], expected)
        self.assertEqual(len({target["source_key"] for target in contract["targets"].values()}), 3)


class Arm64Contract(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tool = runpy.run_path(str(CONTRACT))
        self.release = self.tool["release"]
        self.patch = self.root / "amended.patch"
        self.patch.write_bytes(b"amended patch\n")
        self.release["SOURCE_SHA256"] = sha256(b"source")
        self.release["next_target"].__globals__["SOURCE_SHA256"] = self.release["SOURCE_SHA256"]
        self.inputs = {name: self.build(name) for name in NAMES}

    def build(self, name, patch=b"amended patch\n", source=b"source"):
        folder = self.root / "builds" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"pstack-gatekeeper-{name}").write_bytes(name.encode())
        (folder / self.release["NOTICES"]).write_bytes(f"{name} licenses".encode())
        (folder / self.release["SOURCE"]).write_bytes(source)
        key = self.release["next_target"](tuple(name.split("-")), "0.1.1", patch)["key"]
        (folder / "release.json").write_text(json.dumps({
            "tag": f"gatekeeper-v0.1.1-{name}", "revision": self.release["REVISION"], "build_key": key,
            "go": "go1.25.0",
            "assets": {item.name: {"sha256": sha256(item.read_bytes()), "bytes": item.stat().st_size}
                       for item in folder.iterdir() if item.name != "release.json"},
        }))
        return folder

    def assemble(self, name, inputs=None, **mode):
        output = self.root / name
        output.mkdir()
        self.tool["assemble_next"](inputs or self.inputs, output, self.patch, **mode)
        return output

    def test_three_target_release_reproduces_from_reviewed_metadata(self):
        """GA-1: "One versioned release containing all supported platform binaries.\""""
        candidate = self.assemble("candidate", version="0.1.1")
        text = (candidate / "gatekeeper.json").read_text()
        contract = json.loads(text)
        self.assertEqual((contract["schema"], contract["version"]), (1, "0.1.1"))
        self.assertEqual(contract["targets"].keys(), set(NAMES))
        self.assertEqual(len({target["binary"]["sha256"] for target in contract["targets"].values()}), 3)
        self.assertEqual(sorted(path.name for path in candidate.iterdir()), sorted([
            "gatekeeper.json", "anyharness.patch", "no-mistakes-91d52d7b.tar.gz",
            *(f"pstack-gatekeeper-{name}{suffix}" for name in NAMES for suffix in ("", "-notices.txt"))]))
        for name in NAMES:
            self.assertEqual((candidate / f"pstack-gatekeeper-{name}-notices.txt").read_bytes(),
                             f"{name} licenses".encode())
        final = self.assemble("final", reviewed=contract)
        self.assertEqual((final / "gatekeeper.json").read_text(), text)
        self.assertEqual({path.name for path in final.iterdir()}, {path.name for path in candidate.iterdir()})

    def test_reviewed_release_needs_exactly_its_targets(self):
        """GA-1: "One versioned release containing all supported platform binaries.\""""
        three = json.loads((self.assemble("three", version="0.1.1") / "gatekeeper.json").read_bytes())
        two_inputs = {name: self.inputs[name] for name in NAMES[:2]}
        two = json.loads((self.assemble("two", two_inputs, version="0.1.1") / "gatekeeper.json").read_bytes())
        for label, reviewed, inputs in (("missing", three, two_inputs), ("extra", two, self.inputs)):
            with self.subTest(label), self.assertRaisesRegex(ValueError, "Give exactly the reviewed targets"):
                self.assemble(label, inputs, reviewed=reviewed)
        (self.inputs["linux-arm64"] / "pstack-gatekeeper-linux-arm64").write_bytes(b"rebuilt differently")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: pstack-gatekeeper-linux-arm64"):
            self.assemble("changed", reviewed=three)

    def test_every_target_uses_the_retained_source(self):
        """GA-3: "One maintained Go source tree.\""""
        self.inputs["linux-arm64"] = self.build("linux-arm64", source=b"other source")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: no-mistakes-91d52d7b.tar.gz"):
            self.assemble("candidate", version="0.1.1")

    def test_every_target_uses_the_one_patch(self):
        """GA-4: "One PStack patch.\""""
        contract = json.loads((self.assemble("candidate", version="0.1.1") / "gatekeeper.json").read_bytes())
        self.assertEqual(contract["patch"], {"name": "anyharness.patch", "sha256": sha256(b"amended patch\n")})
        self.inputs["linux-arm64"] = self.build("linux-arm64", patch=b"other patch\n")
        with self.assertRaisesRegex(ValueError, "was not built from this patch as version 0.1.1"):
            self.assemble("other", version="0.1.1")
