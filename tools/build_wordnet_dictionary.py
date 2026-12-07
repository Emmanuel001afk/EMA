#!/usr/bin/env python3
"""Build EMA's compact offline dictionary from the unmodified WordNet 3.0 ZIP.

Source: nltk/nltk_data, packages/corpora/wordnet.zip at Git blob
3c68cd207844f071a5206f7fbed23e5c607ec02f. The WordNet license in the archive
must be included alongside the generated files. A curated modern-English layer
(tools/data/modern_english.tsv: word, part of speech, definition) is merged in
so digital-age vocabulary missing from WordNet 3.0 is still answerable offline.
Output is sorted, deterministic UTF-8 TSV, grouped by initial character and
gzip-compressed with a zero mtime.
Usage: python3 tools/build_wordnet_dictionary.py /path/to/wordnet.zip
"""
import gzip
import hashlib
import io
import pathlib
import sys
import zipfile
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "app/src/main/assets/wordnet"
MODERN = ROOT / "tools/data/modern_english.tsv"
PARTS = {"noun", "verb", "adjective", "adverb"}
# SHA-256 identifies the upstream ZIP, not just its filename.
EXPECTED_SHA256 = "cbda5ea6eef7f36a97a43d4a75f85e07fccbb4f23657d27b4ccbc93e2646ab59"


def load_modern() -> list:
    """Read the curated modern-English layer as (word, pos, definition) rows."""
    if not MODERN.is_file():
        raise SystemExit(f"Missing modern-English layer: {MODERN}")
    entries, seen = [], set()
    for lineno, line in enumerate(MODERN.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != 3:
            raise SystemExit(f"{MODERN}:{lineno}: expected word<TAB>part<TAB>definition")
        word, pos, definition = (field.strip() for field in fields)
        word = word.lower()
        if pos not in PARTS:
            raise SystemExit(f"{MODERN}:{lineno}: unknown part of speech {pos!r}")
        if not word or not definition:
            raise SystemExit(f"{MODERN}:{lineno}: empty field")
        if (word, pos) in seen:
            raise SystemExit(f"{MODERN}:{lineno}: duplicate entry {word!r}/{pos}")
        seen.add((word, pos))
        entries.append((word, pos, definition))
    if not entries:
        raise SystemExit(f"{MODERN}: no entries")
    return entries


def build(source: pathlib.Path) -> None:
    archive = source.read_bytes()
    digest = hashlib.sha256(archive).hexdigest()
    if digest != EXPECTED_SHA256:
        raise SystemExit(f"Unexpected WordNet ZIP SHA-256: {digest}")
    rows = defaultdict(list)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for suffix, part in (("noun", "noun"), ("verb", "verb"), ("adj", "adjective"), ("adv", "adverb")):
            definitions = {}
            for line in z.read(f"wordnet/data.{suffix}").decode("utf-8").splitlines():
                if not line or not line[0].isdigit() or " | " not in line:
                    continue
                header, gloss = line.split(" | ", 1)
                definitions[header.split()[0]] = gloss.strip().replace("\t", " ")
            for line in z.read(f"wordnet/index.{suffix}").decode("utf-8").splitlines():
                if not line or line.startswith(" "):
                    continue
                fields = line.split()
                lemma, count, pointers = fields[0], int(fields[2]), int(fields[3])
                offsets = fields[6 + pointers:6 + pointers + count]
                senses = [definitions[offset] for offset in offsets if offset in definitions]
                if len(senses) != count:
                    raise ValueError(f"Missing WordNet sense: {lemma} {part}")
                key = lemma.replace("_", " ")
                first = key[0] if key[0] in "abcdefghijklmnopqrstuvwxyz" else "other"
                rows[first].append("\t".join([key, part, *senses]))
        exceptions = []
        for suffix, part in (("noun", "noun"), ("verb", "verb"), ("adj", "adjective"), ("adv", "adverb")):
            for line in z.read(f"wordnet/{suffix}.exc").decode("utf-8").splitlines():
                words = line.split()
                if len(words) > 1:
                    exceptions.append("\t".join([words[0].replace("_", " "), part, *[w.replace("_", " ") for w in words[1:]]]))
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "LICENSE.txt").write_bytes(z.read("wordnet/LICENSE"))
        with (OUT / "exceptions.tsv.gz").open("wb") as target:
            with gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as gz:
                gz.write(("\n".join(sorted(exceptions)) + "\n").encode("utf-8"))
    # Merge the curated modern-English layer: extend an existing lemma/part
    # with the extra definition, or create a new row in the right bucket.
    modern = load_modern()
    existing = {}
    for bucket, lines in rows.items():
        for i, line in enumerate(lines):
            key, pos = line.split("\t", 2)[:2]
            existing[(key, pos)] = (bucket, i)
    added = merged = 0
    for word, pos, definition in modern:
        hit = existing.get((word, pos))
        if hit is None:
            first = word[0] if word[0] in "abcdefghijklmnopqrstuvwxyz" else "other"
            rows[first].append("\t".join([word, pos, definition]))
            added += 1
        else:
            bucket, i = hit
            senses = rows[bucket][i].split("\t")
            if definition not in senses[2:]:
                rows[bucket][i] = "\t".join(senses + [definition])
                merged += 1
    for bucket, lines in rows.items():
        payload = ("\n".join(sorted(lines)) + "\n").encode("utf-8")
        with (OUT / f"{bucket}.tsv.gz").open("wb") as target:
            with gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as gz:
                gz.write(payload)
    total = sum(len(v) for v in rows.values())
    print(f"Generated {total:,} entries in {len(rows)} buckets "
          f"({added} modern rows added, {merged} modern senses merged).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(pathlib.Path(sys.argv[1]))
