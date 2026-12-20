import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/restore"
GATE = "pstack-gatekeeper"
WORKSHOP = "pstack-workshop"
SHARED = b"retained dependency\n"


def entry(name, data, component):
    return {
        "name": name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "origin": "fixture@0123456789abcdef",
        "license": "MIT",
        "components": [component],
    }


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trust_temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.trust_temp.cleanup)
        cls.trust = Path(cls.trust_temp.name)
        cls.trusted_tool = cls.trust / "restore"
        shutil.copyfile(TOOL, cls.trusted_tool)
        cls.private_key = cls.trust / "private.pem"
        cls.public_key = cls.trust / "public.pem"
        cls.generate_key(cls.private_key, cls.public_key)
        cls.wrong_private = cls.trust / "wrong-private.pem"
        cls.wrong_public = cls.trust / "wrong-public.pem"
        cls.generate_key(cls.wrong_private, cls.wrong_public)

    @staticmethod
    def generate_key(private, public):
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                        "rsa_keygen_bits:2048", "-out", str(private)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)],
                       check=True, capture_output=True)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        self.allowlist = self.root / "allowlist.json"
        self.media = self.root / "media"
        self.restored = self.root / "restored"
        self.entries = [entry("gate/module.tar", SHARED, GATE),
                        entry("workshop/dependency.tar", SHARED, WORKSHOP),
                        entry("environment/linux-image.tar", b"trial image", GATE)]
        for record in self.entries:
            path = self.inputs / record["name"]
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"trial image" if record["name"].startswith("environment/") else SHARED)
        self.write_allowlist(self.entries)

    def write_allowlist(self, entries):
        self.allowlist.write_text(json.dumps({"schema": 1, "files": entries}))

    def cli(self, tool, *args, success=True):
        result = subprocess.run([sys.executable, "-I", str(tool), *map(str, args)],
                                capture_output=True, text=True, timeout=30)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def collect(self, success=True, output=None):
        return self.cli(TOOL, "collect", "--input-dir", self.inputs, "--allowlist",
                        self.allowlist, "--output", output or self.media, success=success)

    def sign(self, key=None):
        subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key or self.private_key),
                        "-out", str(self.media / "inventory.sig"), str(self.media / "inventory.json")],
                       check=True, capture_output=True)

    def inventory(self):
        return json.loads((self.media / "inventory.json").read_bytes())

    def object_path(self, record):
        return self.media / "objects/sha256" / record["sha256"]

    def verify(self, success=True, key=None):
        return self.cli(self.trusted_tool, "verify", "--media", self.media,
                        "--public-key", key or self.public_key, success=success)

    def unpack(self, success=True, key=None):
        result = self.cli(self.trusted_tool, "unpack", "--media", self.media, "--public-key",
                          key or self.public_key, "--output", self.restored, success=success)
        if not success:
            self.assertFalse(self.restored.exists())
        return result

    def test_shared_objects_restore_from_independent_copy(self):
        (self.inputs / "unlisted.txt").write_bytes(b"unlisted fixture")
        shutil.copyfile(self.private_key, self.inputs / "unlisted-test-key.pem")
        self.collect()
        inventory = self.inventory()
        records = {record["name"]: record for record in inventory["files"]}
        for record in self.entries:
            self.assertEqual(records[record["name"]], record)
        self.assertEqual(set(records), {record["name"] for record in self.entries} |
                         {"tools/restore", "BOOTSTRAP.md"})
        for name in ("tools/restore", "BOOTSTRAP.md"):
            digest = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            self.assertEqual(records[name]["origin"], f"mdsmithaustin/pstack-builds:{name}@sha256:{digest}")
            self.assertEqual(records[name]["license"], "NOASSERTION")
        self.assertEqual(len(list((self.media / "objects/sha256").iterdir())), 4)
        self.assertEqual(self.object_path(self.entries[0]).read_bytes(), SHARED)
        self.assertFalse((self.media / "inventory.sig").exists())
        self.sign()
        actual_files = {path.relative_to(self.media).as_posix() for path in self.media.rglob("*") if path.is_file()}
        expected_files = {f"objects/sha256/{record['sha256']}" for record in records.values()}
        self.assertEqual(actual_files, expected_files | {"inventory.json", "inventory.sig", "BOOTSTRAP.md"})
        backup = self.root / "independent-copy"
        shutil.copytree(self.media, backup)
        shutil.rmtree(self.media)
        shutil.rmtree(self.inputs)
        self.media = backup
        self.assertIn("Verified 5 files", self.verify().stdout)
        self.assertIn("Restored 5 files", self.unpack().stdout)
        self.assertEqual((self.restored / "gate/module.tar").read_bytes(), SHARED)
        self.assertEqual((self.restored / "workshop/dependency.tar").read_bytes(), SHARED)
        self.assertEqual((self.restored / "environment/linux-image.tar").read_bytes(), b"trial image")
        self.assertEqual((self.restored / "tools/restore").read_bytes(), self.trusted_tool.read_bytes())
        self.assertEqual((self.restored / "BOOTSTRAP.md").read_bytes(), (ROOT / "BOOTSTRAP.md").read_bytes())
        self.assertFalse((self.restored / "unlisted.txt").exists())
        (self.restored / "gate/module.tar").write_bytes(b"changed")
        self.assertEqual((self.restored / "workshop/dependency.tar").read_bytes(), SHARED)

    def test_collection_is_deterministic(self):
        self.collect()
        self.write_allowlist(list(reversed(self.entries)))
        second = self.root / "second"
        self.collect(output=second)
        self.assertEqual((second / "inventory.json").read_bytes(), (self.media / "inventory.json").read_bytes())

    def test_collection_checks_all_allowlisted_names_even_for_shared_digest(self):
        (self.inputs / self.entries[1]["name"]).write_bytes(b"wrong dependency!!!\n")
        self.collect(success=False)
        self.assertFalse(self.media.exists())

    def test_missing_and_linked_inputs_are_rejected(self):
        path = self.inputs / self.entries[0]["name"]
        path.unlink()
        self.collect(success=False)
        path.symlink_to(self.inputs / self.entries[1]["name"])
        self.collect(success=False)
        path.unlink()
        path.parent.rmdir()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "module.tar").write_bytes(SHARED)
        path.parent.symlink_to(elsewhere, target_is_directory=True)
        self.collect(success=False)
        self.assertFalse(self.media.exists())

    def test_special_file_is_not_an_input(self):
        path = self.inputs / "empty.tar"
        os.mkfifo(path)
        self.write_allowlist([entry("empty.tar", b"", GATE)])
        self.collect(success=False)
        self.assertFalse(self.media.exists())

    def test_invalid_allowlist_names_are_rejected(self):
        for name in ("../escape", "/absolute", "a/../x", "a//b", "a\\b", "tools/restore",
                     "Gate/module.tar", "gate", "GATE/another.tar", "end."):
            with self.subTest(name=name):
                self.write_allowlist([*self.entries, entry(name, b"extra", GATE)])
                result = self.collect(success=False)
                self.assertIn("file name", result.stderr)
                self.assertFalse(self.media.exists())

    def test_missing_corrupted_and_substituted_objects_are_rejected(self):
        self.collect()
        self.sign()
        obj = self.object_path(self.entries[0])
        for replacement in (None, b"x", b"x" * len(SHARED), b"trial image"):
            with self.subTest(replacement=replacement):
                obj.unlink()
                if replacement is not None:
                    obj.write_bytes(replacement)
                self.verify(success=False)
                self.unpack(success=False)
                if obj.exists():
                    obj.unlink()
                obj.write_bytes(SHARED)
        obj.unlink()
        obj.symlink_to(self.inputs / self.entries[0]["name"])
        self.verify(success=False)
        self.unpack(success=False)

    def test_wrong_or_media_supplied_key_is_rejected(self):
        self.collect()
        self.verify(success=False)
        self.sign()
        self.verify(success=False, key=self.wrong_public)
        self.unpack(success=False, key=self.wrong_public)
        media_key = self.media / "public.pem"
        shutil.copyfile(self.public_key, media_key)
        self.verify(success=False, key=media_key)
        self.unpack(success=False, key=media_key)
        media_key.unlink()
        media_key.symlink_to(self.public_key)
        self.verify(success=False, key=media_key)
        self.sign(self.wrong_private)
        self.verify(success=False)

    def test_inventory_and_signature_tampering_are_rejected(self):
        self.collect()
        self.sign()
        inventory = self.media / "inventory.json"
        original = inventory.read_bytes()
        inventory.write_bytes(b"invalid JSON")
        self.assertIn("inventory signature verification failed", self.verify(success=False).stderr)
        self.unpack(success=False)
        inventory.write_bytes(original)
        (self.media / "inventory.sig").write_bytes(b"substitute")
        self.verify(success=False)
        self.unpack(success=False)

    def test_bootstrap_tool_and_guide_are_authenticated(self):
        self.collect()
        self.sign()
        verifier = next(record for record in self.inventory()["files"] if record["name"] == "tools/restore")
        obj = self.object_path(verifier)
        original = obj.read_bytes()
        obj.write_bytes(b"untrusted verifier")
        self.verify(success=False)
        self.unpack(success=False)
        obj.write_bytes(original)
        guide = self.media / "BOOTSTRAP.md"
        guide.write_bytes(b"untrusted guide")
        self.verify(success=False)
        self.unpack(success=False)

    def test_even_signed_replacement_verifier_must_match_trusted_copy(self):
        self.collect()
        inventory = self.inventory()
        for record in inventory["files"]:
            if record["name"] == "tools/restore":
                replacement = b"raise SystemExit(0)\n"
                record["sha256"] = hashlib.sha256(replacement).hexdigest()
                record["size"] = len(replacement)
                self.object_path(record).write_bytes(replacement)
        (self.media / "inventory.json").write_text(json.dumps(inventory))
        self.sign()
        self.verify(success=False)
        self.unpack(success=False)

    def test_signed_path_traversal_is_rejected(self):
        self.collect()
        inventory = self.inventory()
        inventory["files"].append(entry("../escape", SHARED, GATE))
        (self.media / "inventory.json").write_text(json.dumps(inventory))
        self.sign()
        self.verify(success=False)
        self.unpack(success=False)
        self.assertFalse((self.root / "escape").exists())

    def test_oversized_metadata_is_rejected_before_authentication(self):
        self.collect()
        self.sign()
        for name, limit in (("inventory.json", 16 * 1024 * 1024), ("inventory.sig", 16384)):
            with self.subTest(name=name):
                path = self.media / name
                original = path.read_bytes()
                with path.open("wb") as oversized:
                    oversized.truncate(limit + 1)
                result = self.unpack(success=False)
                self.assertIn(f"{name} exceeds", result.stderr)
                path.write_bytes(original)

    def test_concurrent_empty_output_is_preserved(self):
        stage_output = runpy.run_path(str(TOOL))["stage_output"]
        exists = Path.exists

        def stale_lookup(path):
            return False if path == self.restored else exists(path)

        created = None
        with patch.object(Path, "exists", stale_lookup), self.assertRaises(FileExistsError):
            with stage_output(self.restored) as staging:
                (staging / "file").write_bytes(SHARED)
                self.restored.mkdir()
                created = self.restored.stat()
        assert created is not None
        self.assertTrue(os.path.samestat(created, self.restored.stat()))
        self.assertEqual(list(self.restored.iterdir()), [])

    def test_existing_output_is_preserved(self):
        self.collect()
        inventory = (self.media / "inventory.json").read_bytes()
        self.collect(success=False)
        self.assertEqual((self.media / "inventory.json").read_bytes(), inventory)
        self.sign()
        self.restored.mkdir()
        preserved = self.restored / "keep"
        preserved.write_bytes(b"existing")
        self.cli(self.trusted_tool, "unpack", "--media", self.media, "--public-key",
                 self.public_key, "--output", self.restored, success=False)
        self.assertEqual(list(self.restored.iterdir()), [preserved])
        self.assertEqual(preserved.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
