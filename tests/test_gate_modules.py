import hashlib
import io
import json
from pathlib import Path
import runpy
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

CLI = Path(__file__).resolve().parents[1] / "tools/gate-rehearsal"
MODULE = "example.org/demo/@v/list"


class GateModules(unittest.TestCase):
    def restore(self, media, entries, restored):
        selection = {"pull_request": {"number": 701}, "repositories": {
            "pstack": {"commit": "884b44ae4e5d640855115e695a2c9018df8f17b4"}}}
        (restored / "selection.json").write_text(json.dumps(selection))
        (restored / "go1.25.0.linux-amd64.tar.gz").write_bytes(b"go")
        (restored / "pstack.bundle").write_bytes(b"bundle")
        (restored / "no-mistakes.tar.gz").write_bytes(b"source")
        with tarfile.open(restored / "modules.tar.gz", "w:gz") as archive:
            for name in (".", "./example.org"):
                directory = tarfile.TarInfo(name)
                directory.type = tarfile.DIRTYPE
                archive.addfile(directory)
            member = tarfile.TarInfo("./" + MODULE)
            member.size = len(self.data)
            archive.addfile(member, io.BytesIO(self.data))
            if self.extra:
                archive.addfile(self.extra)

    def test_proxy_contents(self):
        """At 15ccd2ec the rehearsal passed the entire module archive to Docker."""
        rehearse = runpy.run_path(str(CLI))["rehearse"]
        original = b"v1.0.0"
        manifest = {MODULE: hashlib.sha256(original).hexdigest()}
        pins = dict(GO_SHA256=hashlib.sha256(b"go").hexdigest(),
                    MODULE_MANIFEST=hashlib.sha256(json.dumps(manifest).encode()).hexdigest())
        link = tarfile.TarInfo("link")
        link.type = tarfile.SYMTYPE
        link.linkname = MODULE
        cases = [(original, None), (b"v2.0.0", None), (original, tarfile.TarInfo("extra")),
                 (original, tarfile.TarInfo(MODULE)), (original, link)]
        for self.data, self.extra in cases:
            exercise = Mock(return_value={"image": "trial", "dnsDenied": True, "tcpDenied": True})
            restore = dict(authenticated_inventory=Mock(), verify_objects=self.restore)
            with (self.subTest(data=self.data, extra=self.extra), tempfile.TemporaryDirectory() as tmp,
                  patch.object(runpy, "run_path", side_effect=[restore, dict(exercise=exercise)]),
                  patch.dict(rehearse.__globals__, pins, compare=Mock(return_value=[]))):
                if self.extra or self.data != original:
                    with self.assertRaisesRegex(ValueError, "module"):
                        rehearse(None, None, Path(tmp))
                    exercise.assert_not_called()
                else:
                    rehearse(None, None, Path(tmp))
                    exercise.assert_called_once()
                    with tarfile.open(Path(tmp) / "inputs/modules.tar") as staged:
                        self.assertEqual(staged.getnames(), [MODULE])
                        self.assertEqual(staged.extractfile(MODULE).read(), original)
