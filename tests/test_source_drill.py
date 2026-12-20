import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_collect


DRILL = test_collect.ROOT / "tools/source-drill"


class SourceDrillTests(unittest.TestCase):
    def setUp(self):
        fixture = test_collect.CollectionTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.invoke()
        shutil.rmtree(fixture.root / "mdsmithaustin")
        self.source = fixture.output
        self.selection = self.source / "selection.json"
        self.report = json.loads(self.selection.read_bytes())

    def drill(self):
        return subprocess.run([sys.executable, "-I", DRILL, self.source],
                              env={"PATH": os.environ["PATH"], "TMPDIR": str(self.source.parent)},
                              capture_output=True, text=True)

    def test_recover_without_origins_and_discard_scratch(self):
        result = self.drill()
        self.assertEqual(result.returncode, 0, result.stderr)
        for record in self.report["repositories"].values():
            self.assertIn(record["commit"], result.stdout)
            self.assertIn(record["tree"], result.stdout)
        self.assertIn(self.report["pull_request"]["head"], result.stdout)
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

    def test_reject_wrong_selection(self):
        repos = self.report["repositories"]
        pr = self.report["pull_request"]
        for record, key in ((repos["pstack"], "sha256"), (repos["pstack-builds"], "tree"),
                            (repos["pstack"], "commit"), (pr, "head"), (pr, "base"), (pr, "tree")):
            with self.subTest(key=key), patch.dict(record, {key: "0" * len(record[key])}):
                self.selection.write_text(json.dumps(self.report))
                self.assertNotEqual(self.drill().returncode, 0)

    def test_reject_substituted_bundle_even_with_updated_digest(self):
        bundle = self.source / "pstack-builds.bundle"
        shutil.copyfile(self.source / "pstack.bundle", bundle)
        self.report["repositories"]["pstack-builds"].update(
            sha256=hashlib.sha256(bundle.read_bytes()).hexdigest(), size=bundle.stat().st_size)
        self.selection.write_text(json.dumps(self.report))
        self.assertNotEqual(self.drill().returncode, 0)

    def test_reject_damage_in_transit(self):
        copy = shutil.copytree
        digest = self.report["repositories"]["pstack"]["sha256"]

        def corrupt(source, target, *args, **kwargs):
            result = copy(source, target, *args, **kwargs)
            if (Path(target) / "inventory.sig").exists():
                (Path(target) / "objects/sha256" / digest).write_bytes(b"damaged")
            return result

        with patch.object(shutil, "copytree", corrupt), patch.object(sys, "argv", [str(DRILL), str(self.source)]):
            with self.assertRaises(SystemExit) as error:
                runpy.run_path(str(DRILL), run_name="__main__")
            self.assertNotEqual(error.exception.code, 0)
