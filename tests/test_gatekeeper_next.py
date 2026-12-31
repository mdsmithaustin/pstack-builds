from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
RELEASE = TOOLS / "gatekeeper-release"
CONTRACT = TOOLS / "gatekeeper-contract"
PINNED = json.loads(json.dumps(runpy.run_path(str(CONTRACT))["manifest"]((TOOLS / "gatekeeper/anyharness.patch")
                                                                         .read_bytes())))
PACKAGES = ["cmd/no-mistakes", "internal/git", "internal/agent", "internal/config", "internal/cli",
            "internal/daemon", "internal/db", "internal/pipeline/steps"]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class NextKeys(unittest.TestCase):
    def test_next_keys_follow_the_published_rules(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process.\""""
        tool = runpy.run_path(str(RELEASE))
        published = tool["PATCH"].read_bytes()
        for platform, target in tool["TARGETS"].items():
            self.assertEqual(tool["next_target"](platform, "0.1.0", published)["key"], target["key"])
        amended = tool["next_target"](("linux", "amd64"), "0.1.1", published + b"\n")
        source_key = tool["source_key"]
        self.assertEqual(tool["next_target"](("darwin", "arm64"), "0.1.1", published + b"\n")["key"],
                         source_key(("darwin", "arm64"), published + b"\n"))
        self.assertEqual(amended["tag"], "gatekeeper-v0.1.1-linux-amd64")
        self.assertRegex(amended["key"], "^[0-9a-f]{24}$")
        self.assertNotEqual(amended["key"], tool["TARGETS"][("linux", "amd64")]["key"])
        with self.assertRaisesRegex(ValueError, "Use a version such as 0.1.1"):
            tool["next_target"](("linux", "amd64"), "0.1.1/../x", published)


class NextBuild(unittest.TestCase):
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
        self.tool["SOURCES"][self.tool["REVISION"]] = sha256(self.source.read_bytes())
        (self.root / "goroot").mkdir()
        (self.root / "goroot/LICENSE").write_text("go bsd\n")
        self.patch = b"amended patch\n"
        self.stamped = []

    def run_release(self, pins, name="release", go="go1.25.0"):
        def run(command, **options):
            stdout = ""
            if command[:2] == ["go", "env"]:
                stdout = f"{go}\nlinux\namd64\n{self.root / 'goroot'}\n"
            elif command[:2] == ["go", "test"]:
                stdout = "".join(json.dumps(dict(Action="pass", Test="TestPstack",
                                                 Package="github.com/kunchenguid/no-mistakes/" + package)) + "\n"
                                 for package in PACKAGES)
            elif command[:2] == ["go", "build"]:
                self.stamped.append(command[command.index("-ldflags") + 1])
                Path(command[command.index("-o") + 1]).write_bytes(b"engine " + self.patch)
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

    def test_candidate_build_records_digests_it_was_not_given(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process.\""""
        output = self.run_release(self.candidate)
        key = self.tool["next_target"](("linux", "amd64"), "0.1.1", self.patch)["key"]
        self.assertEqual(self.stamped, [f"-X github.com/kunchenguid/no-mistakes/internal/ipc.PstackBuild={key}"])
        names = ("pstack-gatekeeper-linux-amd64", "pstack-gatekeeper-notices.txt", "no-mistakes-91d52d7b.tar.gz")
        self.assertEqual(json.loads((output / "release.json").read_bytes()), {
            "tag": "gatekeeper-v0.1.1-linux-amd64", "revision": self.tool["REVISION"], "build_key": key,
            "go": "go1.25.0",
            "assets": {name: {"sha256": sha256((output / name).read_bytes()), "bytes": (output / name).stat().st_size}
                       for name in names},
        })

    def test_unpublished_versions_need_the_current_go(self):
        """Matt, 2026-12-31: "include the Go upgrade in this work (off Go 1.25.0)". 0.1.1 is published from Go 1.25.0."""
        def candidate(platform):
            return self.tool["next_target"](platform, "0.2.0", self.patch), self.patch

        with self.assertRaisesRegex(SystemExit, "Install native go1.27.5"):
            self.run_release(candidate, "old-go")
        self.assertFalse((self.root / "old-go").exists())
        output = self.run_release(candidate, "current-go", go="go1.27.5")
        self.assertEqual(json.loads((output / "release.json").read_bytes())["go"], "go1.27.5")
        self.assertIn("== go1.27.5\n", (output / "pstack-gatekeeper-notices.txt").read_text())
        targets = {platform: dict(candidate(platform)[0], sha256="0" * 64, notices_sha256="1" * 64)
                   for platform in self.tool["TARGETS"]}
        contract = self.tool["manifest"](self.patch, "0.2.0", targets)
        self.assertEqual(contract["go"], "1.27.5")
        with self.assertRaisesRegex(ValueError, "Contract does not match"):
            self.tool["checked"](dict(contract, go="1.25.0"), self.patch)

    def test_new_go_never_reuses_the_published_keys(self):
        """GATEKEEPER-RELEASE.md: "The builder refuses the published patch for a new version.\""""
        published = self.tool["PATCH"].read_bytes()
        self.assertEqual(self.tool["next_target"](("darwin", "arm64"), "0.1.1", published)["go"], "go1.25.0")
        with self.assertRaisesRegex(ValueError, "Change the patch for 0.2.0"):
            self.tool["next_target"](("darwin", "arm64"), "0.2.0", published)

    def reviewed(self, digests, patch_bytes=None):
        targets = {platform: dict(self.tool["next_target"](platform, "0.1.1", self.patch),
                                  sha256=digests[0], notices_sha256=digests[1])
                   for platform in self.tool["TARGETS"]}
        contract = self.tool["manifest"](self.patch, "0.1.1", targets)
        patch = patch_bytes or self.patch
        pins = self.tool["checked"](contract, patch)
        return lambda platform: (pins[platform], patch)

    def test_rebuild_must_match_the_reviewed_contract(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process.\""""
        first = json.loads((self.run_release(self.candidate) / "release.json").read_bytes())["assets"]
        digests = (first["pstack-gatekeeper-linux-amd64"]["sha256"], first["pstack-gatekeeper-notices.txt"]["sha256"])
        again = self.run_release(self.reviewed(digests), "again")
        self.assertEqual(json.loads((again / "release.json").read_bytes())["assets"], first)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: pstack-gatekeeper-linux-amd64"):
            self.run_release(self.reviewed(("0" * 64, digests[1])), "changed")
        self.assertFalse((self.root / "changed").exists())
        with self.assertRaisesRegex(ValueError, "Contract does not match the source, patch and version"):
            self.run_release(self.reviewed(digests, b"other patch\n"), "other")
        self.assertFalse((self.root / "other").exists())


class NextContract(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tool = runpy.run_path(str(CONTRACT))
        release = self.tool["release"]
        self.patch = self.root / "amended.patch"
        self.patch.write_bytes(b"amended patch\n")
        self.inputs = {}
        release["SOURCES"][release["REVISION"]] = sha256(b"source")
        for platform, target in release["TARGETS"].items():
            name = "-".join(platform)
            folder = self.inputs[name] = self.root / name
            folder.mkdir()
            (folder / target["binary"]).write_bytes(name.encode())
            (folder / release["NOTICES"]).write_bytes(f"{name} licenses".encode())
            (folder / release["source_name"](release["REVISION"])).write_bytes(b"source")
            key = release["next_target"](platform, "0.1.1", self.patch.read_bytes())["key"]
            (folder / "release.json").write_text(json.dumps({
                "tag": f"gatekeeper-v0.1.1-{name}", "revision": PINNED["revision"], "build_key": key,
                "go": "go1.25.0",
                "assets": {item.name: {"sha256": sha256(item.read_bytes()), "bytes": item.stat().st_size}
                           for item in folder.iterdir()},
            }))

    def assemble(self, name, **mode):
        output = self.root / name
        output.mkdir()
        self.tool["assemble_next"](self.inputs, output, self.patch, **mode)
        return output

    def test_candidate_contract_uses_the_schema_one_shape(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process."
        GK-2: "Prove it on both platforms without publishing an unnecessary release.\""""
        output = self.assemble("candidate", version="0.1.1")
        contract = json.loads((output / "gatekeeper.json").read_bytes())
        self.assertEqual(contract.keys(), PINNED.keys())
        self.assertEqual((contract["schema"], contract["version"], contract["go"], contract["revision"]),
                         (1, "0.1.1", PINNED["go"], PINNED["revision"]))
        self.assertEqual(contract["patch"], {"name": "anyharness.patch", "sha256": sha256(b"amended patch\n")})
        self.assertEqual(contract["targets"].keys(), {"darwin-arm64", "linux-amd64"})
        for name, target in contract["targets"].items():
            self.assertEqual(target.keys(), PINNED["targets"][name].keys())
            self.assertEqual(target["key"], json.loads((self.inputs[name] / "release.json").read_bytes())["build_key"])
            self.assertEqual(target["binary"], {"name": PINNED["targets"][name]["binary"]["name"],
                                                "sha256": sha256(name.encode())})
            self.assertEqual(target["notices"]["sha256"], sha256(f"{name} licenses".encode()))
            self.assertNotEqual(target["source_key"], PINNED["targets"][name]["source_key"])
        self.assertEqual((output / "anyharness.patch").read_bytes(), b"amended patch\n")

    def test_reviewed_contract_reassembles_byte_for_byte(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process.\""""
        text = (self.assemble("candidate", version="0.1.1") / "gatekeeper.json").read_text()
        output = self.assemble("final", reviewed=json.loads(text))
        self.assertEqual((output / "gatekeeper.json").read_text(), text)
        self.assertEqual({path.name for path in output.iterdir()},
                         {path.name for path in (self.root / "candidate").iterdir()})

    def test_reviewed_contract_rejects_other_assets(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process.\""""
        reviewed = json.loads((self.assemble("candidate", version="0.1.1") / "gatekeeper.json").read_bytes())
        (self.inputs["linux-amd64"] / "pstack-gatekeeper-linux-amd64").write_bytes(b"rebuilt differently")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: pstack-gatekeeper-linux-amd64"):
            self.assemble("changed", reviewed=reviewed)
        for field, value in (("version", "0.1.2"), ("schema", 2)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Contract does not match"):
                self.assemble(f"edited-{field}", reviewed={**reviewed, field: value})
        self.patch.write_bytes(b"another patch\n")
        with self.assertRaisesRegex(ValueError, "Contract does not match"):
            self.assemble("other-patch", reviewed=reviewed)

    def test_candidate_refuses_builds_of_another_patch(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process.\""""
        report = self.inputs["darwin-arm64"] / "release.json"
        data = json.loads(report.read_bytes())
        data["build_key"] = PINNED["targets"]["darwin-arm64"]["key"]
        report.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "was not built from this patch as version 0.1.1"):
            self.assemble("candidate", version="0.1.1")

    def test_candidate_rejects_assets_replaced_after_build(self):
        """At a90614c a replaced Mac binary became the candidate pin despite its build report."""
        for name, folder in self.inputs.items():
            for asset in (f"pstack-gatekeeper-{name}", "pstack-gatekeeper-notices.txt"):
                with self.subTest(name=name, asset=asset):
                    before = (folder / asset).read_bytes()
                    (folder / asset).write_bytes(b"x" * len(before))
                    with self.assertRaises(ValueError):
                        self.assemble(f"{name}-{asset}", version="0.1.1")
                    (folder / asset).write_bytes(before)

    def test_candidate_rejects_another_version_even_with_the_expected_key(self):
        """At a90614c the same Mac patch had the same key across versions."""
        for name, folder in self.inputs.items():
            report = folder / "release.json"
            data = json.loads(report.read_bytes())
            report.write_text(json.dumps({**data, "tag": f"gatekeeper-v0.1.2-{name}"}))
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.assemble(f"wrong-tag-{name}", version="0.1.1")
            report.write_text(json.dumps(data))


class NextCommandLine(unittest.TestCase):
    def test_both_tools_reject_inconsistent_metadata_before_using_build_inputs(self):
        """At a90614c only the assembler rejected a contract naming Go 1.26.0."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reviewed = root / "reviewed.json"
            for field, value in (("go", "1.26.0"), ("schema", 2), ("revision", "other"),
                                 ("source_key", "0" * 24), ("key", "0" * 24)):
                contract = deepcopy(PINNED)
                if field in ("source_key", "key"):
                    contract["targets"]["linux-amd64"][field] = value
                else:
                    contract[field] = value
                reviewed.write_text(json.dumps(contract))
                for tool, extra in ((RELEASE, ["--source", "unused"]),
                                    (CONTRACT, ["--darwin-arm64", "unused", "--linux-amd64", "unused"])):
                    with self.subTest(tool=tool.name, field=field):
                        result = subprocess.run([sys.executable, "-I", tool, root / "out", *extra,
                                                 "--patch", TOOLS / "gatekeeper/anyharness.patch",
                                                 "--contract", reviewed],
                                                env={"PATH": ""}, capture_output=True, text=True)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("Contract does not match", result.stderr)
                        self.assertFalse((root / "out").exists())

    def test_patch_needs_a_version_or_contract(self):
        """GK-1: "I would close that gap with one targeted Builds PR that supports preparing the next release,
        reviewing its generated metadata, and reproducing it through the normal verification process.\""""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for tool, extra in ((RELEASE, ["--source", "unused"]),
                                (CONTRACT, ["--darwin-arm64", "unused", "--linux-amd64", "unused"])):
                for flags in (["--patch", "unused"], ["--version", "0.1.1"], ["--contract", "unused"],
                              ["--patch", "unused", "--version", "0.1.1", "--contract", "unused"]):
                    with self.subTest(tool=tool.name, flags=flags):
                        result = subprocess.run([sys.executable, "-I", tool, root / "out", *extra, *flags],
                                                capture_output=True, text=True)
                        self.assertEqual(result.returncode, 2)
                        self.assertRegex(result.stderr, "Use --patch with --version or --contract|not allowed with")
            self.assertEqual(list(root.iterdir()), [])
