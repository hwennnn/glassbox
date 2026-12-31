"""The public lab is made from isolated fictional sessions, with an explicit review boundary."""

import gzip
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab.lessons.base import find
from website.scripts.record import SITE, checked, pick, record


class Recordings(unittest.TestCase):
    def test_unexpected_content(self):
        self.assertEqual(pick({"step": 1, "unreviewed": "omit"}, "step"), {"step": 1})
        for text in (
            "person@example.invalid",
            "counts@dockside.example",
            "/Users/example/sample",
            "http://example.invalid",
            "127.0.0.1",
            "GLASSBOX_DATA",
            "api_key",
            "Bearer example",
            "BEGIN PRIVATE KEY",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                checked({"texts": {"raw": json.dumps({"messages": [text]})}})

    def test_approved_examples(self):
        folder = SITE / "recordings"
        review = json.loads((folder / "review.json").read_text())
        for key, digest in review.items():
            with self.subTest(key=key):
                raw = (
                    (folder / "lessons.json").read_bytes()
                    if key == "lessons"
                    else gzip.decompress((folder / f"{key}.json.gz").read_bytes())
                )
                self.assertEqual(hashlib.sha256(checked(json.loads(raw))).hexdigest(), digest)

    def test_isolated_simulator_matches_both_journal_outcomes(self):
        lesson = find(2)
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, {"GLASSBOX_DATA": home, "GLASSBOX_BASE_URL": "https://example.invalid"}),
        ):
            for n, variant in enumerate(lesson.variants, 1):
                data = record(lesson, variant)
                expected = gzip.decompress((SITE / f"recordings/2-{n}.json.gz").read_bytes())
                self.assertEqual(hashlib.sha256(checked(data)).digest(), hashlib.sha256(expected).digest())
                world = data["summary"]["world"]
                self.assertEqual(len(world["bank"]["payments"]), 1)
                self.assertEqual(len(world["mail"]), 2 if "journal" in variant.off else 1)
                self.assertGreater(data["r1"]["cockpit"]["health"]["takeovers"], 0)
            self.assertEqual(list(Path(home).iterdir()), [])
