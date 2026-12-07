"""Offline dictionary packaging and source-data sanity checks."""
import gzip
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app/src/main/assets/wordnet"
MODERN = ROOT / "tools/data/modern_english.tsv"
PARTS = {"noun", "verb", "adjective", "adverb"}


class WordNetAssetsTest(unittest.TestCase):
    def test_license_and_all_buckets_are_packaged(self):
        license_text = (ASSETS / "LICENSE.txt").read_text()
        self.assertIn("WordNet 3.0 Copyright 2006 by Princeton University", license_text)
        for name in "abcdefghijklmnopqrstuvwxyz":
            self.assertTrue((ASSETS / f"{name}.tsv.gz").is_file(), name)
        self.assertTrue((ASSETS / "other.tsv.gz").is_file())
        with gzip.open(ASSETS / "exceptions.tsv.gz", "rt", encoding="utf-8") as stream:
            self.assertIn("children\tnoun\tchild\n", stream.read())

    def test_entries_cover_multiple_senses_and_real_world_words(self):
        cases = {"b": ("bank", "financial institution"), "p": ("photosynthesis", "photosynthesis"),
                 "r": ("resilience", "resilience"), "l": ("love", "love")}
        for bucket, (word, expected) in cases.items():
            with gzip.open(ASSETS / f"{bucket}.tsv.gz", "rt", encoding="utf-8") as stream:
                matches = [line for line in stream if line.startswith(word + "\t")]
            self.assertTrue(matches, word)
            self.assertIn(expected, " ".join(matches).lower())
        with gzip.open(ASSETS / "b.tsv.gz", "rt", encoding="utf-8") as stream:
            bank = [line for line in stream if line.startswith("bank\tnoun\t")][0]
        self.assertGreater(len(bank.rstrip("\n").split("\t")), 4)

    def test_modern_english_layer_is_valid_and_packaged(self):
        rows = []
        for line in MODERN.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            fields = line.split("\t")
            self.assertEqual(3, len(fields), line)
            word, pos, definition = fields
            self.assertEqual(word, word.lower())
            self.assertIn(pos, PARTS, word)
            self.assertTrue(definition.strip(), word)
            rows.append((word, pos, definition))
        self.assertGreaterEqual(len(rows), 120)
        self.assertEqual(len(rows), len(set((w, p) for w, p, _ in rows)), "duplicate entries")
        cases = {
            ("p", "podcast"): "audio program",
            ("s", "selfie"): "self-taken",
            ("e", "emoji"): "digital image",
            ("p", "phishing"): "trusted organisations",
            ("o", "offline"): "not connected to the internet",
            ("b", "bitcoin"): "cryptocurrency",
            ("w", "wi-fi"): "wireless networking technology",
        }
        for (bucket, word), fragment in cases.items():
            with gzip.open(ASSETS / f"{bucket}.tsv.gz", "rt", encoding="utf-8") as stream:
                matches = [line for line in stream if line.startswith(word + "\t")]
            self.assertTrue(matches, word)
            self.assertIn(fragment, " ".join(matches), word)

    def test_modern_definitions_merge_into_existing_lemmas(self):
        # unicorn exists in WordNet 3.0; the modern startup sense must be appended.
        with gzip.open(ASSETS / "u.tsv.gz", "rt", encoding="utf-8") as stream:
            unicorn = [line for line in stream if line.startswith("unicorn\tnoun\t")][0]
        self.assertIn("imaginary creature", unicorn)
        self.assertIn("billion dollars", unicorn)

    def test_bucket_lemma_and_part_keys_are_unique(self):
        buckets = [p for p in sorted(ASSETS.glob("*.tsv.gz")) if p.name != "exceptions.tsv.gz"]
        self.assertEqual(27, len(buckets))
        for path in buckets:
            seen = set()
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                for line in stream:
                    fields = line.rstrip("\n").split("\t")
                    key = (fields[0], fields[1])
                    self.assertNotIn(key, seen, f"{path.name}: duplicate {key}")
                    seen.add(key)


if __name__ == "__main__":
    unittest.main()
