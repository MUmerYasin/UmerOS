"""Regression + mutation tests for security/antivirus/signatures.py (H253).

H253 covers two findings:

1. **Fake signature DB** — builtins included obviously synthetic placeholder
   hashes (Zeus, CryptoMiner, Mirai), so the engine detected essentially no real
   malware (only EICAR was genuine). One entry (WannaCry) stored a 64-hex
   SHA-256 in the ``md5`` field.
2. **Silent JSON-error swallow** — ``_load_custom_signatures`` caught
   ``JSONDecodeError``/``KeyError`` with ``pass``, failing open on a malformed
   DB (custom detections silently vanished).

These tests pin the fix:
* the built-in set is labelled a demo database and keeps only sourced,
  well-formed entries (no synthetic placeholders);
* malformed / invalid custom databases are logged and refused
  (``SignatureDatabaseError``), never silently ignored;
* custom-signature round-tripping no longer assumes exactly five builtins.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

import json
import os
import tempfile
import unittest

from security.antivirus import signatures as sigmod
from security.antivirus.signatures import (
    BUILTIN_DB_IS_DEMO,
    Signature,
    SignatureDatabase,
    SignatureDatabaseError,
    ThreatLevel,
)

PLACEHOLDER_HASHES = [
    "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6",  # CryptoMiner placeholder
    "9b86644c5a44d822e11a7b9a5b8c0e0a5c9b9a9a3d7f6e5d4c3b2a1f0e1d2c3b",  # Zeus
    "5e23b86b39a15c35e91c034e5b6a8c0f",  # Mirai
]


def _db(tmp, content=None):
    path = os.path.join(tmp, "signatures_db.json")
    if content is not None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))
    return path


class BuiltinDataIsDemoAndHonest(unittest.TestCase):
    def test_flagged_as_demo(self):
        self.assertTrue(BUILTIN_DB_IS_DEMO)
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            stats = db.get_stats()
            self.assertTrue(stats["builtin_db_is_demo"])
            self.assertEqual(stats["builtin_signatures"], 2)
            self.assertEqual(stats["total_signatures"], 2)

    def test_placeholders_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            for h in PLACEHOLDER_HASHES:
                self.assertNotIn(h, db.hash_index)
            names = {s.name for s in db.signatures}
            self.assertNotIn("Zeus-Trojan", names)
            self.assertNotIn("CryptoMiner-Generic", names)
            self.assertNotIn("Mirai-Botnet", names)

    def test_hashes_are_well_formed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            for s in db.signatures:
                if s.md5 is not None:
                    self.assertEqual(len(s.md5), 32, f"{s.name} md5 length")
                    int(s.md5, 16)
                if s.sha256 is not None:
                    self.assertEqual(len(s.sha256), 64, f"{s.name} sha256 length")
                    int(s.sha256, 16)

    def test_every_builtin_has_a_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            for s in db.signatures:
                self.assertTrue(s.source, f"{s.name} has no provenance")

    def test_eicar_lookup_by_md5_and_sha256(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            m = db.lookup_hash("44d88612fea8a8f36de82e1278abb02f")
            s = db.lookup_hash(
                "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f"
            )
            self.assertIsNotNone(m)
            self.assertIs(m, s)
            self.assertEqual(m.name, "EICAR-Test-File")

    def test_wannacry_is_sha256_not_md5(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            wc = db.lookup_hash(
                "ed01ebfbc9eb5bbea545af4d01bf5f1071661840480439c6e5babe8e080e41aa"
            )
            self.assertIsNotNone(wc)
            self.assertEqual(wc.name, "WannaCry-Ransomware")
            self.assertIsNone(wc.md5)
            self.assertEqual(len(wc.sha256), 64)

    def test_lookup_is_case_insensitive(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            self.assertIsNotNone(
                db.lookup_hash("44D88612FEA8A8F36DE82E1278ABB02F")
            )
            sig = db.lookup_hash("44d88612fea8a8f36de82e1278abb02f")
            self.assertTrue(sig.matches_hash("44D88612FEA8A8F36DE82E1278ABB02F"))


class CustomDbStrictParsing(unittest.TestCase):
    def test_valid_custom_db_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _db(tmp, {
                "signatures": [{
                    "name": "My-Test-Sig",
                    "threat_level": "high",
                    "category": "trojan",
                    "sha256": "a" * 64,
                    "description": "custom",
                    "source": "unit-test",
                }]
            })
            db = SignatureDatabase(db_path=path)
            self.assertEqual(db._builtin_count, 2)
            self.assertEqual(len(db.signatures), 3)
            got = db.lookup_hash("a" * 64)
            self.assertIsNotNone(got)
            self.assertEqual(got.name, "My-Test-Sig")
            self.assertEqual(got.source, "unit-test")

    def test_malformed_json_is_refused_and_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _db(tmp, "{not valid json")
            with self.assertLogs("security.antivirus.signatures", level="ERROR"):
                with self.assertRaises(SignatureDatabaseError):
                    SignatureDatabase(db_path=path)

    def test_non_object_top_level_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _db(tmp, "[]")
            with self.assertRaises(SignatureDatabaseError):
                SignatureDatabase(db_path=path)

    def test_signatures_not_a_list_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _db(tmp, {"signatures": {}})
            with self.assertRaises(SignatureDatabaseError):
                SignatureDatabase(db_path=path)

    def test_invalid_threat_level_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _db(tmp, {"signatures": [{"name": "x", "threat_level": "bogus"}]})
            with self.assertRaises(SignatureDatabaseError):
                SignatureDatabase(db_path=path)

    def test_missing_name_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _db(tmp, {"signatures": [{"threat_level": "high"}]})
            with self.assertRaises(SignatureDatabaseError):
                SignatureDatabase(db_path=path)

    def test_missing_file_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = SignatureDatabase(db_path=os.path.join(tmp, "absent.json"))
            self.assertEqual(len(db.signatures), 2)


class CustomRoundTrip(unittest.TestCase):
    def test_save_and_reload_custom_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "custom.json")
            db = SignatureDatabase(db_path=path)
            db.add_signature(Signature(
                name="Custom-1",
                threat_level=ThreatLevel.HIGH,
                category="trojan",
                sha256="b" * 64,
                source="unit-test",
            ))
            db.add_signature(Signature(
                name="Custom-2",
                threat_level=ThreatLevel.MEDIUM,
                category="adware",
                md5="c" * 32,
            ))
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            names = [s["name"] for s in saved["signatures"]]
            self.assertEqual(names, ["Custom-1", "Custom-2"],
                             "file must contain custom signatures only, not builtins")
            db2 = SignatureDatabase(db_path=path)
            self.assertEqual(db2._builtin_count, 2)
            self.assertEqual(len(db2.signatures), 4)
            self.assertIsNotNone(db2.lookup_hash("b" * 64))
            self.assertIsNotNone(db2.lookup_hash("c" * 32))


if __name__ == "__main__":
    unittest.main()
