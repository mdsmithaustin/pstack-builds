import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WRAPPER = Path(__file__).resolve().parent / "workshop/with-cache.sh"


class WorkshopCache(unittest.TestCase):
    def test_dispose_only_the_cache_created_for_this_command(self):
        with tempfile.TemporaryDirectory(prefix="workshop scratch ") as tmp:
            scratch = Path(tmp).resolve()
            shared = scratch / "shared cache"
            shared.mkdir()
            marker = shared / "marker"
            marker.write_text("keep")
            for setting in (None, "", str(shared)):
                for status in (0, 42):
                    with self.subTest(setting=setting, status=status):
                        env = dict(os.environ, TMPDIR=str(scratch))
                        env.pop("XDG_CACHE_HOME", None)
                        if setting is not None:
                            env["XDG_CACHE_HOME"] = setting
                        result = subprocess.run(
                            ["bash", WRAPPER, "sh", "-c",
                             'cd "$XDG_CACHE_HOME" && pwd && touch data && exit "$1"', "test", str(status)],
                            env=env, capture_output=True, text=True,
                        )
                        self.assertEqual(result.returncode, status, result.stderr)
                        cache = Path(result.stdout.strip())
                        if setting:
                            self.assertEqual(cache, shared)
                            self.assertTrue((shared / "data").is_file())
                        else:
                            self.assertEqual(cache.parent, scratch)
                            self.assertFalse(cache.exists())
                        self.assertEqual(marker.read_text(), "keep")
