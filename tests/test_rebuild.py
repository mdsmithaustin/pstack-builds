import contextlib
import io
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_collect


DRIVER = test_collect.ROOT / "tools/rebuild"
TRIAL = runpy.run_path(str(DRIVER))["trial"]


class RebuildTests(unittest.TestCase):
    def test_reject_another_restored_merge(self):
        fixture = test_collect.CollectionTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.invoke()
        result = subprocess.run([sys.executable, "-I", DRIVER, fixture.output], capture_output=True)
        self.assertIn(b"Source rehearsal passed", result.stdout)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"Collect (network=", result.stdout)

    def exercise(self, fail=None, probe=None):
        volumes = iter(["inputs", "first", "second"])
        removed = []
        runs = []
        output = io.StringIO()

        def docker(args, **kwargs):
            if args[:3] == ["docker", "volume", "rm"]:
                removed.append(args[3])
                return
            self.assertEqual(args[:2], ["docker", "run"])
            runs.append(args)
            stdout = b""
            if "recipe collect " in args[-1]:
                stdout = b"24.04 147 " + b"a" * 64 + b" " + b"b" * 64
            if "recipe compare " in args[-1]:
                stdout = b"c" * 64
            if "recipe source " in args[-1] or "recipe reference " in args[-1]:
                stdout = b'{"dnsDenied":true,"tcpDenied":true}\n::warning::candidate\n'
                if len(runs) == fail and probe is not None:
                    return subprocess.CompletedProcess(args, 0, probe)
            if len(runs) == fail:
                return subprocess.CompletedProcess(args, 1, b"::warning::candidate")
            return subprocess.CompletedProcess(args, 0, stdout)

        with patch.object(subprocess, "check_output", side_effect=volumes), \
                patch.object(subprocess, "run", docker), contextlib.redirect_stdout(output):
            if fail:
                with self.assertRaises(ValueError):
                    TRIAL("image", "/recipe")
                self.assertEqual(len(runs), fail)
                self.assertNotIn("Identical", output.getvalue())
                self.assertNotIn("::warning::", output.getvalue())
            else:
                TRIAL("image", "/recipe")
                self.assertIn("c" * 64, output.getvalue())
                self.assertNotIn("::warning::", output.getvalue())
                for label in ("Source build 1", "Source build 2", "Reference build"):
                    self.assertIn(f"{label} DNS denied, TCP denied", output.getvalue())
        self.assertCountEqual(removed, ["inputs"] if fail == 1 else ["inputs", "first", "second"])
        return runs

    def test_source_builds_have_no_reference_or_previous_output(self):
        collect, first, second, reference, compare = self.exercise()
        for args in (collect, first, second, reference, compare):
            self.assertEqual(args[args.index("--network") + 1], "bridge" if args is collect else "none")
            self.assertEqual(args[args.index("--user") + 1], "ubuntu")
            self.assertNotIn("docker.sock", " ".join(args))
        for args, volume in ((first, "first"), (second, "second")):
            self.assertCountEqual([arg for arg in args if arg.startswith("type=volume")], [
                "type=volume,src=inputs,volume-subpath=inputs/source,dst=/inputs,readonly",
                f"type=volume,src={volume},dst=/home/ubuntu",
            ])
            self.assertIn("--store-digest " + "a" * 64, args[-1])
        self.assertIn("--reference-digest " + "b" * 64, reference[-1])
        self.assertIn("cmp /one/lavish-axi-0.1.100.tgz /two/lavish-axi-0.1.100.tgz", compare[-1])
        self.assertIn("recipe compare /npm /one/lavish-axi-0.1.100.tgz", compare[-1])

    def test_stop_and_remove_volumes_after_each_failure(self):
        for step in range(1, 6):
            with self.subTest(step=step):
                self.exercise(fail=step)

    def test_reject_missing_or_failed_network_probes(self):
        for step in (2, 3, 4):
            for probe in (b"", b'{"dnsDenied":true,"tcpDenied":false}', b'{"dnsDenied":false,"tcpDenied":true}'):
                with self.subTest(step=step, probe=probe):
                    self.exercise(fail=step, probe=probe)
