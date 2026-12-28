import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

CLI = Path(__file__).resolve().parents[1] / "tools/workshop-mac"
CLIENT = "8453c2643342f5ca65a935f7e764288efc7e3e45e8af7f2e13b4b4fad61b51ab"


class MacWorkshop(unittest.TestCase):
    def test_requires_same_edit_and_pilot_on_both_visits(self):
        """MR-2 "Stay laser-focused on proving we can restore /workshop without upstream access." """
        evidence = runpy.run_path(str(CLI))["browser_evidence"]
        first = f"open served {CLIENT} and closed with edit"
        second = f"reopen served {CLIENT} and closed with edit"
        self.assertEqual(evidence(first + "\n" + second)["edit"], "edit")
        for bad in ("", first, second + "2", second.replace(CLIENT, "0" * 64)):
            with self.subTest(reopen=bad), self.assertRaises(ValueError):
                evidence(first + "\n" + bad)

    @unittest.skipUnless(os.getenv("PSTACK_MAC_MEDIA"), "requires signed Mac media and Apple silicon")
    def test_signed_rehearsal(self):
        """MR-1 "Proceed on autopilot with Mac Workshop recovery and repeatable builds through pstack-builds."
        MR-2 "Stay laser-focused on proving we can restore /workshop without upstream access."
        """
        report = json.loads(subprocess.check_output([sys.executable, "-I", CLI, os.environ["PSTACK_MAC_MEDIA"],
                                                     os.environ["PSTACK_MAC_KEY"]]))
        self.assertEqual(report["pstack"], "aa9cfa6003cd22f2a575c5b679cc74b9524cc2ad")
        first, second = report["builds"]
        self.assertGreater(first["bytes"], 0)
        self.assertEqual(first["bytes"], second["bytes"])
        self.assertNotEqual(first["browser"]["edit"], second["browser"]["edit"])
        for build in report["builds"]:
            self.assertEqual(build["sha256"], "670a520a4bbd44182cc6c221a7b72d51bafb41b93aa59c5a9333fc3aa9f01d00")
            self.assertEqual(build["isolation"], {"dnsDenied": True, "tcpDenied": True})
            self.assertEqual(build["browser"]["client"], CLIENT)
