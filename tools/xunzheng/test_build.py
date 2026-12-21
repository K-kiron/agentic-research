"""Safety checks for private local builds, using synthetic inputs only."""
import tempfile
import unittest
from pathlib import Path

from zipfile import ZipFile

import build_viewer
from evidence import verified_files


class BuildTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)

    def test_refuse_any_checkout_and_existing_directories(self):
        with self.assertRaises(FileExistsError):
            build_viewer.check_output(self.folder)
        (self.folder / ".git").touch()
        with self.assertRaises(ValueError):
            build_viewer.check_output(self.folder / "nested" / "local-export")

    def test_reject_untrusted_archive_manifest(self):
        path = self.folder / "fake.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("Taste_Ablation/manifest.sha256", b"")
        with self.assertRaisesRegex(ValueError, "manifest"):
            verified_files(path)

    def test_reject_modified_script_without_publishing_output(self):
        (self.folder / "data.js").write_text("window.TRIALS=[];", encoding="utf8")
        target = self.folder / "output"
        with self.assertRaisesRegex(ValueError, "Unknown original"):
            build_viewer.build(target, viewer=self.folder)
        self.assertFalse(target.exists())

    def test_offline_bundle_contains_local_scripts_only(self):
        for name in build_viewer.LOCAL_DATA:
            (self.folder / name).write_text("/* fixture */", encoding="utf8")
        build_viewer.bundle(self.folder)
        page = (self.folder / "Xunzheng.html").read_text("utf8")
        self.assertIn("connect-src 'none'", page)
        self.assertNotIn("<script src=", page)
        self.assertEqual(page.count("/* fixture */"), 2)

    def test_reject_embedded_end_tag(self):

        (self.folder / "data.js").write_text("</ScRiPt>", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "end tag"):
            build_viewer.bundle(self.folder)
