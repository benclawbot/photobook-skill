import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from PIL import Image

from scripts import build_photobook as book
from scripts.prepare_photobook import prepare


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.photos, work = root / "photos", root / "work"
        self.photos.mkdir()
        for name in ("red", "blue"):
            Image.new("RGB", (4, 8), name).save(self.photos / (name + ".png"))
        prepare(self.photos, work)
        self.manifest = work / "photos.csv"
        self.pdf = root / "album.pdf"
        self.sibling = root / "album.layout.pdf"
        self.sibling.write_bytes(b"unrelated")
        with self.manifest.open(newline="", encoding="utf-8-sig") as stream:
            self.rows = list(csv.DictReader(stream))
        self.rows[0]["theme"] = "Blue"
        self.rows[1]["nature"] = "yes"
        self.review()

    def review(self):
        with self.manifest.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(self.rows[0]))
            writer.writeheader()
            writer.writerows(self.rows)

    def build(self, order=None):
        font = Path(book.__file__).resolve().parents[1] / "assets" / "Pecita.otf"
        book.build(self.manifest, self.photos, self.pdf, None, "Test", font, order)

    def test_repeat_preparation_preserves_review(self):
        saved = self.manifest.read_bytes()
        with self.assertRaises(FileExistsError):
            prepare(self.photos, self.manifest.parent)
        self.assertEqual(saved, self.manifest.read_bytes())

    def test_comma_in_title_partial_order_and_private_layout(self):
        self.build("Earth, Water, Weather")
        self.assertEqual(self.sibling.read_bytes(), b"unrelated")
        with pymupdf.open(self.pdf) as pdf:
            self.assertEqual(len(pdf), 6)
            self.assertIn("Earth, Water, Weather", pdf[1].get_text())
            self.assertIn("Blue", pdf[3].get_text())

    def test_failed_build_cleans_private_layout(self):
        with patch.object(book, "add_type", side_effect=ValueError("Bad font")) as add:
            with self.assertRaisesRegex(ValueError, "Bad font"):
                self.build()
            layout = add.call_args.args[0]
            self.assertNotEqual(layout.parent, self.pdf.parent)
            self.assertFalse(layout.parent.exists())
        self.assertEqual(self.sibling.read_bytes(), b"unrelated")

    def test_changed_photo_rejected_before_composition(self):
        (self.photos / "red.png").write_bytes((self.photos / "blue.png").read_bytes())
        with patch.object(book, "compose") as compose:
            with self.assertRaisesRegex(ValueError, "changed.*red.png"):
                self.build()
            compose.assert_not_called()

    def test_missing_digest(self):
        self.rows[0]["sha256"] = ""
        self.review()
        with self.assertRaisesRegex(ValueError, "Missing SHA-256"):
            self.build()

    def test_unknown_title(self):
        with self.assertRaisesRegex(ValueError, "Unknown section.*Green"):
            self.build("Blue;Green")
        self.assertFalse(self.pdf.exists())
