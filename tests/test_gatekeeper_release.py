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
VERSION_M = """pstack-gatekeeper: go1.25.0
\tpath\tgithub.com/kunchenguid/no-mistakes/cmd/no-mistakes
\tmod\tgithub.com/kunchenguid/no-mistakes\t(devel)\t
\tdep\tgithub.com/BurntSushi/toml\tv1.0.0\th1:a=
\tdep\tgolang.org/x/sys\tv0.1.0\th1:b=
\t=>\tgolang.org/x/sys\tv0.2.0\th1:c=
\tbuild\tCGO_ENABLED=1
"""


class GatekeeperRelease(unittest.TestCase):
    def setUp(self):
        self.tool = runpy.run_path(str(CLI))

    def test_bundled_modules_follow_replacements(self):
        result = subprocess.CompletedProcess([], 0, stdout=VERSION_M)
        with patch.object(subprocess, "run", return_value=result):
            modules = self.tool["bundled_modules"](Path("binary"), {})
        self.assertEqual(modules, [["github.com/BurntSushi/toml", "v1.0.0"], ["golang.org/x/sys", "v0.2.0"]])

    def test_notices_include_every_bundled_license(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "LICENSE").write_text("upstream mit\n")
            (root / "go").mkdir()
            (root / "go/LICENSE").write_text("go bsd\n")
            toml = root / "cache/github.com/!burnt!sushi/toml@v1.0.0"
            toml.mkdir(parents=True)
            (toml / "COPYING").write_text("toml mit\n")
            (toml / "README.md").write_text("not a license\n")
            sqlite = root / "cache/modernc.org/sqlite@v1.48.1"
            sqlite.mkdir(parents=True)
            (sqlite / "LICENSE").write_text("sqlite bsd\n")
            (sqlite / "SQLITE-LICENSE").write_text("sqlite public domain\n")
            (sqlite / "CONTRIBUTORS").write_text("not a license\n")
            modules = [["github.com/BurntSushi/toml", "v1.0.0"], ["modernc.org/sqlite", "v1.48.1"]]
            text = self.tool["notices"](root / "LICENSE", root / "go", modules, root / "cache")
            for expected in ("upstream mit", "go bsd", "github.com/BurntSushi/toml v1.0.0 COPYING\n\ntoml mit",
                             "modernc.org/sqlite v1.48.1 SQLITE-LICENSE\n\nsqlite public domain"):
                self.assertIn(expected, text)
            self.assertNotIn("not a license", text)
            (toml / "COPYING").unlink()
            with self.assertRaisesRegex(ValueError, "Missing license: github.com/BurntSushi/toml"):
                self.tool["notices"](root / "LICENSE", root / "go", modules, root / "cache")

    def test_changed_source_stops_before_build(self):
        calls = []

        def run(command, **options):
            calls.append(command)
            stdout = "go1.25.0\ndarwin\narm64\n/goroot\n" if command[:2] == ["go", "env"] else ""
            return subprocess.CompletedProcess(command, 0, stdout=stdout)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source.tar.gz").write_bytes(b"changed")
            (root / "work").mkdir()
            (root / "stage").mkdir()
            args = type("Args", (), dict(pstack=root, source=root / "source.tar.gz", proxy=None,
                                         output=root / "release"))
            release = self.tool["release"]
            with (patch.object(subprocess, "run", side_effect=run),
                  patch("shutil.which", return_value="/go/bin/go"),
                  self.assertRaisesRegex(ValueError, "SHA-256 mismatch: no-mistakes-91d52d7b.tar.gz")):
                release(args, root / "work", root / "stage")
            self.assertFalse((root / "release").exists())
        self.assertFalse(any(sys.executable in map(str, command) for command in calls))

    @unittest.skipUnless(sys.platform == "darwin" and os.getenv("PSTACK_GATEKEEPER_SOURCE"),
                         "requires Apple silicon, Go 1.25.0 and the source")
    def test_release(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            proxy = ["--proxy", os.environ["PSTACK_GATEKEEPER_PROXY"]] if os.getenv("PSTACK_GATEKEEPER_PROXY") else []
            subprocess.run([sys.executable, "-I", CLI, os.environ.get("PSTACK_REPO", "unused-checkout"), output,
                            "--source", os.environ["PSTACK_GATEKEEPER_SOURCE"], *proxy], check=True)
            report = json.loads((output / "release.json").read_bytes())
            self.assertEqual(report["tag"], "gatekeeper-macos-arm64-f640bc52f")
            self.assertEqual(report["build_key"], "f7a0022e15820ca6aa090d15")
            for name, digest in {
                "pstack-gatekeeper-darwin-arm64": "0708c8dcab2b25ab116d14100867db6736a34fa8caedbacab190f1761a0a311c",
                "pstack-gatekeeper-notices.txt": "7110e7768fa795707e6b731359d1835aad930ea9ffeb1d851efed75c61d5332c",
                "no-mistakes-91d52d7b.tar.gz": "b7c7215c84ec4c57c25b4d660bc11a8808eacebd85b8268a505116203894611d",
            }.items():
                asset = output / name
                self.assertEqual(hashlib.sha256(asset.read_bytes()).hexdigest(), digest)
                self.assertEqual(report["assets"][name], {"sha256": digest, "bytes": asset.stat().st_size})
            self.assertEqual(sorted(path.name for path in output.iterdir()), sorted([*report["assets"], "release.json"]))
