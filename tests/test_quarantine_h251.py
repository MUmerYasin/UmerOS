"""Regression + mutation tests for security/antivirus/quarantine.py (H251).

H251 covers two findings against the quarantine store:

1. **Arbitrary write on restore** — ``restore_file`` wrote back to the absolute
   ``original_path`` recorded in attacker-tamperable ``quarantine.json`` with a
   ``os.makedirs(os.path.dirname(original_path), ...)`` in front of it, so a
   tampered entry yielded arbitrary-file-write / path-traversal.
2. **Irreversible deletion on quarantine** — ``quarantine_file`` did
   ``os.remove(file_path)`` after copying, destroying the original.

These tests pin the fix:
* restore refuses (fail-closed) any target that escapes the captured scan root;
* quarantine copies (leaves the original in place) instead of deleting;
* the store directory is 0700 and the metadata file 0600 (POSIX);
* malformed / unknown-key metadata is tolerated, never a crash.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

import json
import os
import stat
import sys
import tempfile
import unittest

from security.antivirus.quarantine import QuarantineManager, QuarantineEntry
from security.antivirus.scanner import ScanReport, ScanResult
from security.antivirus.engine import AntivirusEngine
from security.antivirus.signatures import ThreatLevel

IS_POSIX = sys.platform != "win32"


def _write_file(path, data=b"hello-threat\n"):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


class QuarantineStorePermissions(unittest.TestCase):
    """The store must not be world-readable (H251: default umask was leaked)."""

    def test_store_dir_and_metadata_are_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            qm = QuarantineManager(quarantine_dir=os.path.join(tmp, "q"))
            dir_mode = stat.S_IMODE(os.stat(qm._quarantine_dir).st_mode)
            meta_mode = stat.S_IMODE(os.stat(qm._meta_path).st_mode)
            if IS_POSIX:
                self.assertEqual(dir_mode, 0o700, "quarantine dir must be 0700")
                self.assertEqual(meta_mode, 0o600, "quarantine.json must be 0600")
            else:
                # On Windows chmod is partial; just ensure the files exist.
                self.assertTrue(os.path.isdir(qm._quarantine_dir))
                self.assertTrue(os.path.exists(qm._meta_path))


class QuarantineIsReversible(unittest.TestCase):
    """H251: quarantine must COPY, never delete, the original (H251)."""

    def test_original_survives_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            victim = _write_file(os.path.join(tmp, "infected", "bad.exe"))
            qm = QuarantineManager(quarantine_dir=os.path.join(tmp, "q"))
            entry = qm.quarantine_file(
                victim, "EICAR", "high", "signature", md5="x", sha256="y"
            )
            self.assertIsNotNone(entry)
            self.assertTrue(os.path.exists(victim),
                            "original must NOT be deleted on quarantine")
            self.assertTrue(os.path.exists(entry.quarantine_path))

    def test_legitimate_restore_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            victim = _write_file(os.path.join(tmp, "infected", "bad.exe"),
                                 b"payload-bytes")
            qm = QuarantineManager(quarantine_dir=os.path.join(tmp, "q"))
            entry = qm.quarantine_file(victim, "EICAR", "high", "signature")
            self.assertTrue(qm.restore_file(entry.id))
            self.assertTrue(os.path.exists(victim))
            with open(victim, "rb") as f:
                self.assertEqual(f.read(), b"payload-bytes")
            self.assertTrue(entry.restored)


class RestoreRefusesTamperedPath(unittest.TestCase):
    """H251 core: a tampered restore target outside the scan root is refused."""

    def _tamper(self, qm, outside_path):
        data = json.loads(open(qm._meta_path, "r").read())
        for entry in data.values():
            entry["original_path"] = outside_path
        with open(qm._meta_path, "w") as f:
            json.dump(data, f)

    def test_refuse_arbitrary_write_outside_scan_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            victim = _write_file(os.path.join(tmp, "infected", "bad.exe"))
            qm = QuarantineManager(quarantine_dir=os.path.join(tmp, "q"))
            entry = qm.quarantine_file(victim, "EICAR", "high", "signature")
            self.assertIsNotNone(entry)

            # Outside the captured scan root (tmp/infected) but inside the
            # test's own temp tree, so the assertion is hermetic/cleanable.
            outside_abs = os.path.join(tmp, "PWNED_target", "evil.sh")
            self._tamper(qm, outside_abs)

            # Re-load the tampered metadata and attempt restore.
            qm2 = QuarantineManager(quarantine_dir=os.path.join(tmp, "q"))
            result = qm2.restore_file(entry.id)
            self.assertFalse(result, "restore must refuse a tampered target")
            self.assertFalse(os.path.exists(outside_abs),
                             "ARBITRARY WRITE must not happen")

    def test_refuse_traversal_escape_inside_root_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            victim = _write_file(os.path.join(tmp, "infected", "bad.exe"))
            qm = QuarantineManager(quarantine_dir=os.path.join(tmp, "q"))
            entry = qm.quarantine_file(victim, "EICAR", "high", "signature")
            # Traversal embedded in the stored name: tmp/infected/.. resolves
            # to tmp/escape_me.txt (above the scan root, inside the temp tree).
            escape = os.path.join(tmp, "escape_me.txt")
            stored = os.path.join(tmp, "infected", "..", "escape_me.txt")
            self._tamper(qm, stored)
            qm2 = QuarantineManager(quarantine_dir=os.path.join(tmp, "q"))
            self.assertFalse(qm2.restore_file(entry.id))
            self.assertFalse(os.path.exists(escape))


class MalformedMetadataTolerated(unittest.TestCase):
    """Unknown / malformed metadata keys must not crash the manager (DoS)."""

    def test_unknown_key_skipped_not_crashed(self):
        with tempfile.TemporaryDirectory() as tmp:
            qdir = os.path.join(tmp, "q")
            os.makedirs(qdir, exist_ok=True)
            meta = {
                "Q-good": {
                    "id": "Q-good",
                    "original_path": os.path.join(tmp, "a.txt"),
                    "quarantine_path": os.path.join(qdir, "Q-good_a.txt"),
                    "threat_name": "X",
                    "threat_level": "high",
                    "detection_method": "sig",
                    "quarantined_at": 1.0,
                    "file_size": 1,
                    "md5": "",
                    "sha256": "",
                    "scan_root": tmp,
                    "restored": False,
                },
                "Q-bad": {
                    "id": "Q-bad",
                    "bogus": "extra",  # unknown key -> must be skipped
                },
            }
            with open(os.path.join(qdir, "quarantine.json"), "w") as f:
                json.dump(meta, f)
            qm = QuarantineManager(quarantine_dir=qdir)  # must not raise
            self.assertIn("Q-good", qm._entries)
            self.assertNotIn("Q-bad", qm._entries)

    def test_corrupt_json_starts_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            qdir = os.path.join(tmp, "q")
            os.makedirs(qdir, exist_ok=True)
            with open(os.path.join(qdir, "quarantine.json"), "w") as f:
                f.write("{not valid json")
            qm = QuarantineManager(quarantine_dir=qdir)
            self.assertEqual(qm._entries, {})


class EngineThreatLevelNormalization(unittest.TestCase):
    """Engine must accept both ThreatLevel enum and the API's string (no crash)."""

    def test_string_threat_level_does_not_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            victim = _write_file(os.path.join(tmp, "bad.exe"))
            eng = AntivirusEngine(quarantine_dir=os.path.join(tmp, "q"))
            report = ScanReport(
                file_path=victim,
                result=ScanResult.THREAT_FOUND,
                threat_name="X",
                threat_level="medium",  # string, as api_server sends it
                detection_method="manual",
            )
            entry = eng.quarantine_threat(report)
            self.assertIsNotNone(entry)
            self.assertEqual(entry.threat_level, "medium")

    def test_enum_threat_level_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            victim = _write_file(os.path.join(tmp, "bad.exe"))
            eng = AntivirusEngine(quarantine_dir=os.path.join(tmp, "q"))
            report = ScanReport(
                file_path=victim,
                result=ScanResult.THREAT_FOUND,
                threat_name="X",
                threat_level=ThreatLevel.HIGH,
                detection_method="manual",
            )
            entry = eng.quarantine_threat(report)
            self.assertIsNotNone(entry)
            self.assertEqual(entry.threat_level, "high")

    def test_missing_threat_level_defaults_to_medium(self):
        with tempfile.TemporaryDirectory() as tmp:
            victim = _write_file(os.path.join(tmp, "bad.exe"))
            eng = AntivirusEngine(quarantine_dir=os.path.join(tmp, "q"))
            report = ScanReport(
                file_path=victim,
                result=ScanResult.THREAT_FOUND,
                threat_name="X",
                threat_level=None,
                detection_method="manual",
            )
            entry = eng.quarantine_threat(report)
            self.assertIsNotNone(entry)
            self.assertEqual(entry.threat_level, "medium")


if __name__ == "__main__":
    unittest.main()
