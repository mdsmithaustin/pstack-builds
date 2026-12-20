import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InstallerTest(unittest.TestCase):
    def test_missing_or_changed_archive(self):
        """IN-2 "Run a negative test with a required input removed and another with a changed digest." """
        with tempfile.TemporaryDirectory() as tmp:
            inputs = Path(tmp) / "installer"
            shutil.copytree(ROOT / "installer", inputs)
            archive = inputs / "skills-1.11.0.tgz"
            for content in (None, b"substitution"):
                with self.subTest(content=content):
                    if content:
                        archive.write_bytes(content)
                    result = subprocess.run(
                        [sys.executable, "-I", ROOT / "tools/installer", "exercise", inputs, tmp],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(archive.name, result.stderr)
                    self.assertIn("integrity mismatch" if content else "No such file", result.stderr)

    def test_graph(self):
        """IN-3 "Include the installer, its dependency graph, test fixtures, licenses, operating system libraries, compilers, verification tools and dependency files." """
        packages = json.loads((ROOT / "installer/package-lock.json").read_bytes())["packages"]
        self.assertEqual(packages[""]["dependencies"], {"skills": "1.11.0"})
        self.assertEqual(set(packages), {"", "node_modules/skills", "node_modules/tar",
                                         "node_modules/nostics", "node_modules/yaml"})
        self.assertEqual(set(packages["node_modules/skills"]["dependencies"]), {"tar", "nostics", "yaml"})
        lock = (ROOT / "installer/package-lock.json").read_bytes()
        self.assertEqual(hashlib.sha256(lock).hexdigest(),
                         "3c60566bc7a4ec3f9668a1e3b55fe65169473701b8df51580f415927d9feec38")
