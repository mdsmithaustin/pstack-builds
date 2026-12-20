import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[1] / "tools/gate-rehearsal"


class GateRehearsal(unittest.TestCase):
    def test_bad_signature_stops_before_docker(self):
        """GB-1 "Verify the signed inventory using the independently retained public key." """
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "media"
            media.mkdir()
            (media / "inventory.json").write_text("{}")
            (media / "inventory.sig").write_bytes(b"bad")
            key = Path(tmp) / "trial.pub"
            key.write_text("wrong key")
            docker = Path(tmp) / "docker"
            docker.write_text('#!/bin/sh\ntouch "$0.called"\n')
            docker.chmod(0o700)
            result = subprocess.run([sys.executable, "-I", CLI, media, key], capture_output=True,
                                    env=dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}"))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"signature verification failed", result.stderr)
            self.assertFalse(Path(tmp, "docker.called").exists())

    def test_require_two_complete_matching_runs(self):
        """GB-5 "Compare two clean rebuilds." """
        compare = runpy.run_path(str(CLI))["compare"]
        good = "a" * 24 + "\nlegacy\n" + ("b" * 64 + "\n") * 3 + "missing rejected\nchanged rejected\n"
        for second in ("", good.replace("b", "c"), good.split("missing")[0]):
            with self.subTest(second=second), patch.object(subprocess, "check_output", side_effect=[good, second]):
                with self.assertRaises(ValueError):
                    compare("image", Path("/inputs"))

    @unittest.skipUnless(os.getenv("PSTACK_GATE_MEDIA"), "requires signed local media and Docker")
    def test_signed_rehearsal(self):
        """GB-2 "Load the environment from local media."
        GB-3 "Record the isolation settings and a failed external connectivity check."
        GB-4 "Run the component recipe and its checks without Actions, remote setup steps or hidden host tools."
        GB-6 "Run a negative test with a required input removed and another with a changed digest."
        """
        report = json.loads(subprocess.check_output([sys.executable, "-I", CLI, os.environ["PSTACK_GATE_MEDIA"],
                                                     os.environ["PSTACK_GATE_KEY"]]))
        env = report["environment"]
        self.assertEqual(env["network"], "none")
        self.assertTrue(env["dnsDenied"] and env["tcpDenied"])
        self.assertRegex(env["image"], r"^sha256:[a-f0-9]{64}$")
        self.assertEqual(report["pstack"], "884b44ae4e5d640855115e695a2c9018df8f17b4")
        first, second = report["builds"]
        self.assertEqual(first, second)
        self.assertRegex(first["buildId"], r"^[a-f0-9]{24}$")
        self.assertTrue(first["version"])
        for name in ("inventory", "license", "executable"):
            self.assertRegex(first[name], r"^[a-f0-9]{64}$")
        self.assertEqual(first["controls"], ["missing rejected", "changed rejected"])
