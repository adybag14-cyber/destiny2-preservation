from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


backup_archive = load_script("backup_archive")
integrity = load_script("integrity")


class IntegrityBackupTests(unittest.TestCase):
    def test_integrity_create_and_verify_detects_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            storage = temp / "storage"
            (storage / "manifests").mkdir(parents=True)
            (storage / "manifests" / "sample.json").write_text('{"ok": true}\n', encoding="utf-8")
            (storage / "backups").mkdir()
            (storage / "backups" / "ignored.bin").write_bytes(b"ignored")

            manifest_path = storage / "integrity" / "latest.json"
            manifest = integrity.create_manifest(
                storage,
                manifest_path,
                exclude_prefixes=("archive-index/", "backups/", "cleanroom/", "integrity/", "mirrors/"),
            )
            self.assertEqual(manifest["file_count"], 1)

            verified = integrity.verify_manifest(storage, manifest_path)
            self.assertTrue(verified["ok"])

            (storage / "manifests" / "sample.json").write_text('{"ok": false}\n', encoding="utf-8")
            verified_after_change = integrity.verify_manifest(storage, manifest_path)
            self.assertFalse(verified_after_change["ok"])
            self.assertEqual(verified_after_change["mismatched"][0]["path"], "manifests/sample.json")

    def test_backup_pack_verify_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            storage = temp / "storage"
            (storage / "catalog").mkdir(parents=True)
            (storage / "catalog" / "catalog.sqlite").write_bytes(b"catalog bytes")
            (storage / "pages").mkdir()
            (storage / "pages" / "latest.json").write_text('{"pages": []}\n', encoding="utf-8")
            (storage / "mirrors").mkdir()
            (storage / "mirrors" / "generated-copy.json").write_text('{"ignored": true}\n', encoding="utf-8")
            (storage / "archive-index").mkdir()
            (storage / "archive-index" / "latest.json").write_text('{"ignored": true}\n', encoding="utf-8")

            archive_path = temp / "backup.zip"
            packed = backup_archive.pack_archive(storage, archive_path)
            self.assertTrue(packed["ok"])
            self.assertEqual(packed["file_count"], 2)

            verified = backup_archive.verify_archive(archive_path)
            self.assertTrue(verified["ok"])
            self.assertEqual(verified["expected_files"], 2)

            restore_target = temp / "restore"
            restored = backup_archive.restore_archive(archive_path, restore_target, overwrite=False)
            self.assertTrue(restored["ok"])
            self.assertEqual(restored["restored_files"], 2)
            self.assertEqual(
                (restore_target / "storage" / "catalog" / "catalog.sqlite").read_bytes(),
                b"catalog bytes",
            )

            with self.assertRaises(RuntimeError):
                backup_archive.restore_archive(archive_path, restore_target, overwrite=False)


if __name__ == "__main__":
    unittest.main()
