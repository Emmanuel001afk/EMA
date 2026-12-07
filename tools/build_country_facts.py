#!/usr/bin/env python3
"""Build EMA's offline country-facts table from three pinned open datasets.

Sources (SHA-256 identifies each archive, not just its filename):
  * country-json@2.3.0 (MIT)          - spine rows + secondary fields
  * country-data-list@1.7.0 (MIT)     - ISO alpha-3 / currency / dialing for extras
  * CIA World Factbook JSON (CC0)     - population, capital, independence, area overlay

Output: app/src/main/java/com/ema/assistant/EmaCountryFactsData.kt (sorted,
deterministic) plus license copies under app/src/main/assets/licenses/.
Usage: python3 tools/build_country_facts.py \
         /path/country-json.tgz /path/country-data-list.tgz /path/factbook.tar.gz
"""
import hashlib
import html
import json
import pathlib
import re
import sys
import tarfile
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_KT = ROOT / "app/src/main/java/com/ema/assistant/EmaCountryFactsData.kt"
OUT_LICENSES = ROOT / "app/src/main/assets/licenses"

EXPECTED_SHA256 = {
    "country-json.tgz": "e39fc12fb4efac3b66b4a30b810ee02a4204d1faa8ab33f8e446fcf27f11eef9",
    "country-data-list-1.7.0.tgz": "7b27ff221497f03965347f9782af3609ad232a91ce1ceedd6f982158ee3a15b0",
    "factbook-master.tar.gz": "a7c6d997b3b40adb5c113627d0d35bc22e59498d7412f411ae29277c9447fcd7",
}

# Factbook SUMMARY name -> country-json name (their code lists disagree on names).
ALIAS = {
    "Burma": "Myanmar",
    "Cote d'Ivoire": "Ivory Coast",
    "Congo DR": "The Democratic Republic of Congo",
    "East Timor": "Timor-Leste",
    "Fiji": "Fiji Islands",
    "French Southern and Antarctic Lands": "French Southern territories",
    "Macau": "Macao",
    "Macedonia": "North Macedonia",
    "Micronesia": "Micronesia, Federated States of",
    "Pitcairn Islands": "Pitcairn",
    "Svalbard": "Svalbard and Jan Mayen",
    "Jan Mayen": "Svalbard and Jan Mayen",
    "Swaziland": "Eswatini",
    "The Bahamas": "Bahamas",
    "The Gambia": "Gambia",
    "US Virgin Islands": "Virgin Islands, U.S.",
    "British Virgin Islands": "Virgin Islands, British",
    "Vatican City (Holy See)": "Holy See (Vatican City State)",
}

# country-json omits the continent for three crown dependencies; geography is
# fixed knowledge recorded here so "where is Jersey" can answer honestly.
CONTINENT_OVERRIDE = {
    "Guernsey": "Europe",
    "Isle of Man": "Europe",
    "Jersey": "Europe",
}
# Factbook-only rows worth keeping as extra countries (not in country-json).
EXCLUDE_EXTRAS = {"European Union"}
# country-json lists East Timor and Timor-Leste as separate rows for one country.
MERGE_PAIR = ("East Timor", "Timor-Leste")
# Neither source carries a structured continent for the extras; geography is
# fixed knowledge recorded here so "where is Taiwan" can answer honestly.
EXTRA_GEO = {
    "Taiwan": ("Asia", "Eastern Asia"),
    "Kosovo": ("Europe", "Southern Europe"),
    "Curacao": ("North America", "Caribbean"),
    "Sint Maarten": ("North America", "Caribbean"),
    "Saint Martin": ("North America", "Caribbean"),
    "Saint Barthelemy": ("North America", "Caribbean"),
}
# ISO alpha-2 for the extras (their Factbook codes are not ISO codes).
EXTRA_ISO2 = {
    "Taiwan": "TW",
    "Kosovo": "XK",
    "Curacao": "CW",
    "Sint Maarten": "SX",
    "Saint Martin": "MF",
    "Saint Barthelemy": "BL",
}
EXTRA_CURRENCY_NAME = {
    "TWD": "New Taiwan dollar",
    "EUR": "Euro",
    "ANG": "Netherlands Antillean guilder",
}

JUNK_CAPITAL = {"none", "no official", "no official capital", "see country notes"}


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract(archive: pathlib.Path, dest: pathlib.Path) -> pathlib.Path:
    with tarfile.open(archive) as tf:
        tf.extractall(dest)
    return dest


def load_country_json(root: pathlib.Path) -> dict:
    # npm tarball layout: package/src/*.json
    candidates = list(root.glob("**/country-by-name.json"))
    if not candidates:
        raise SystemExit("country-by-name.json not found in archive")
    src = candidates[0].parent
    def field(filename, key):
        data = json.loads((src / filename).read_text(encoding="utf-8"))
        return {row["country"]: row.get(key) for row in data}
    names = [row["country"] for row in json.loads((src / "country-by-name.json").read_text(encoding="utf-8"))]
    return {
        "names": names,
        "capital": field("country-by-capital-city.json", "city"),
        "population": field("country-by-population.json", "population"),
        "currency_code": field("country-by-currency-code.json", "currency_code"),
        "currency_name": field("country-by-currency-name.json", "currency_name"),
        "continent": field("country-by-continent.json", "continent"),
        "region": field("country-by-region-in-world.json", "location"),
        "languages": field("country-by-languages.json", "languages"),
        "area": field("country-by-surface-area.json", "area"),
        "dial": field("country-by-calling-code.json", "calling_code"),
        "independence": field("country-by-independence-date.json", "independence"),
        "dish": field("country-by-national-dish.json", "dish"),
        "iso": field("country-by-iso-numeric.json", "iso"),
        "iso2": field("country-by-abbreviation.json", "abbreviation"),
    }


def load_cdl(path: pathlib.Path) -> dict:
    """Parse the ESM bundle with per-entry regexes (single-quoted JS, not JSON)."""
    text = path.read_text(encoding="utf-8")
    entries = {}
    for chunk in text.split("alpha2: '")[1:]:
        alpha2 = chunk.split("'", 1)[0]
        if len(alpha2) != 2:
            continue
        def grab(pattern):
            m = re.search(pattern, chunk)
            return m.group(1) if m else ""
        def quoted_list(pattern):
            m = re.search(pattern, chunk)
            return re.findall(r"'([^']+)'", m.group(1)) if m else []
        entries[alpha2] = {
            "alpha3": grab(r"alpha3: '([A-Z]{3})'"),
            "dial": (quoted_list(r"countryCallingCodes: \[([^\]]*)\]") or [""])[0].lstrip("+"),
            "currency": (quoted_list(r"currencies: \[([^\]]*)\]") or [""])[0],
            "name": grab(r"name: '([^']*)'"),
        }
    return entries


def parse_summary(path: pathlib.Path):
    section, rows = None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("### "):
            section = line[4:].split(" (")[0]
        m = re.match(r"^`([a-z]{2})` (.+)$", line.strip())
        if m:
            rows.append((section, m.group(1), m.group(2).strip()))
    return rows


def clean_space(text) -> str:
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def clean_capital(text) -> str:
    t = clean_space(text)
    if not t or t.lower() in JUNK_CAPITAL:
        return ""
    t = re.sub(r"\s*\([^)]*\)", "", t)  # drop parentheticals first (may span ';')
    t = re.sub(r"\s*;\s*note\b[^;]*", "", t, flags=re.I)  # drop fb "note - ..." clauses
    t = re.sub(r"\bnote\s*-[^;]*", "", t, flags=re.I)
    parts = []
    for piece in t.split(";"):
        piece = piece.split(" is the ", 1)[0]  # "Nay Pyi Taw is the administrative capital"
        piece = piece.strip(" ,")
        low = piece.lower()
        if piece and low not in JUNK_CAPITAL and not low.startswith("see "):
            parts.append(piece)
    joined = "; ".join(parts[:4])
    return joined if len(joined) <= 60 else ""


def parse_int(text):
    m = re.match(r"\s*([\d,]+)", text or "")
    return int(m.group(1).replace(",", "")) if m else None


def clean_independence(text, cj_year):
    t = clean_space(text).split(";")[0]
    t = re.sub(r"\s*\([^)]*\)", "", t).strip(" ,")
    low = t.lower()
    if not low or low.startswith("no official date") or low.startswith("no data"):
        return str(cj_year) if cj_year else ""
    m = re.search(r"(\d{1,2} [A-Za-z]+ \d{4})", t)
    if m:
        return m.group(1)
    m = re.match(r"(\d{4})", t)
    if m:
        return m.group(1)
    return str(cj_year) if cj_year else ""


def parse_area(text):
    m = re.search(r"([\d,.]+)\s*sq km", text or "")
    if not m:
        return None
    raw = m.group(1).replace(",", "")
    return float(raw)


def fb_fields(entry: dict) -> dict:
    gov = entry.get("Government") or {}
    people = entry.get("People and Society") or {}
    geo = entry.get("Geography") or {}
    capital = clean_capital(((gov.get("Capital") or {}).get("name") or {}).get("text"))
    pop_text = ((people.get("Population") or {}).get("total") or {}).get("text")
    ind = clean_independence(((gov.get("Independence") or {}).get("text")), None)
    area_block = geo.get("Area") or {}
    area_text = (area_block.get("total ") or area_block.get("total") or {}).get("text")
    return {
        "capital": capital,
        "population": parse_int(pop_text),
        "independence": ind,
        "area": parse_area(area_text),
    }


def clean_field(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        text = str(int(value)) if value == int(value) else str(value)
    else:
        text = str(value)
    return clean_space(text).replace("\t", " ")


class Row:
    def __init__(self, name):
        self.name = name
        self.iso2 = self.iso3 = self.iso = ""
        self.capital = ""
        self.population = -1
        self.currency_code = self.currency_name = ""
        self.continent = self.region = ""
        self.languages = ""
        self.area = -1.0
        self.dial = ""
        self.independence = ""
        self.dish = ""

    def encode(self) -> str:
        fields = [
            self.name, self.iso2, self.iso3, self.iso, self.capital,
            str(self.population), self.currency_code, self.currency_name,
            self.continent, self.region, self.languages,
            str(self.area), self.dial, self.independence, self.dish,
        ]
        for value in fields:
            if "\t" in value or "\n" in value or "\r" in value:
                raise ValueError(f"Control character in field of {self.name!r}: {value!r}")
        return "\t".join(fields)


def main(argv):
    if len(argv) != 4:
        raise SystemExit(__doc__)
    archives = [pathlib.Path(a) for a in argv[1:]]
    for archive in archives:
        digest = sha256(archive)
        expected = EXPECTED_SHA256.get(archive.name)
        if expected is None or digest != expected:
            raise SystemExit(f"Unexpected SHA-256 for {archive.name}: {digest}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        cj_root = extract(archives[0], tmp / "cj")
        cdl_root = extract(archives[1], tmp / "cdl")
        fb_root = extract(archives[2], tmp / "fb")

        cj = load_country_json(cj_root)
        cdl = load_cdl(next(cdl_root.glob("**/dist/data/countries.js")))
        summary_path = next(fb_root.glob("**/SUMMARY.md"))
        fb_dir = summary_path.parent

        rows = {}
        for name in cj["names"]:
            row = Row(name)
            row.iso2 = clean_field(cj["iso2"].get(name))
            row.iso3 = cdl.get(row.iso2, {}).get("alpha3", "") if row.iso2 else ""
            row.iso = clean_field(cj["iso"].get(name))
            row.population = cj["population"].get(name) if isinstance(cj["population"].get(name), int) else -1
            row.currency_code = clean_field(cj["currency_code"].get(name))
            row.currency_name = clean_field(cj["currency_name"].get(name))
            row.continent = CONTINENT_OVERRIDE.get(name) or clean_field(cj["continent"].get(name))
            row.region = clean_field(cj["region"].get(name))
            langs = cj["languages"].get(name) or []
            row.languages = ", ".join(clean_field(x) for x in langs if clean_field(x))
            area = cj["area"].get(name)
            row.area = float(area) if isinstance(area, (int, float)) else -1.0
            dial = cj["dial"].get(name)
            row.dial = str(int(dial)) if isinstance(dial, (int, float)) else ""
            year = cj["independence"].get(name)
            row.independence = str(int(year)) if isinstance(year, (int, float)) else ""
            row.dish = clean_field(cj["dish"].get(name))
            row.capital = clean_field(cj["capital"].get(name))
            rows[name] = row

        # Factbook overlay: population / capital / independence, area when cj lacks it.
        overlaid, extras, unmatched = 0, [], []
        for section, code, fb_name in parse_summary(summary_path):
            if section in ("Oceans", "World"):
                continue
            target = ALIAS.get(fb_name, fb_name)
            files = list(fb_dir.glob(f"**/{code}.json"))
            if not files:
                unmatched.append((fb_name, "no json"))
                continue
            entry = json.loads(files[0].read_text(encoding="utf-8"))
            overlay = fb_fields(entry)
            if target in rows:
                row = rows[target]
                if overlay["capital"]:
                    row.capital = overlay["capital"]
                if overlay["population"] is not None:
                    row.population = overlay["population"]
                if overlay["independence"]:
                    row.independence = overlay["independence"]
                if row.area < 0 and overlay["area"] is not None:
                    row.area = overlay["area"]
                overlaid += 1
                continue
            if fb_name in EXCLUDE_EXTRAS:
                continue
            if not overlay["capital"] or not overlay["population"]:
                continue  # uninhabited / no capital -> not a country row
            extras.append((fb_name, overlay))

        # Merge cj's duplicated East Timor row into Timor-Leste, then drop it.
        dup, keep = MERGE_PAIR
        if dup in rows and keep in rows:
            source, target = rows.pop(dup), rows[keep]
            for attr in ("iso2", "iso3", "iso", "capital", "currency_code", "currency_name",
                         "continent", "region", "languages", "dial", "independence", "dish"):
                if not getattr(target, attr):
                    setattr(target, attr, getattr(source, attr))
            if target.population < 0 and source.population >= 0:
                target.population = source.population
            if target.area < 0 and source.area >= 0:
                target.area = source.area

        for fb_name, overlay in extras:
            row = Row(fb_name)
            alpha2 = EXTRA_ISO2.get(fb_name, "")
            info = cdl.get(alpha2, {})
            row.iso2 = alpha2
            row.iso3 = info.get("alpha3", "")
            row.capital = overlay["capital"]
            row.population = overlay["population"]
            row.independence = overlay["independence"]
            if overlay["area"] is not None:
                row.area = overlay["area"]
            row.currency_code = info.get("currency", "")
            row.currency_name = EXTRA_CURRENCY_NAME.get(row.currency_code, "")
            row.dial = info.get("dial", "")
            row.continent, row.region = EXTRA_GEO.get(fb_name, ("", ""))
            rows[fb_name] = row

        ordered = [rows[name] for name in sorted(rows, key=str.lower)]
        payload = ",\n".join(f"        {json.dumps(r.encode(), ensure_ascii=False)}"
                             for r in ordered)
        OUT_KT.parent.mkdir(parents=True, exist_ok=True)
        OUT_KT.write_text(
            "// GENERATED by tools/build_country_facts.py - do not edit.\n"
            "// Sources: country-json@2.3.0 (MIT), country-data-list@1.7.0 (MIT),\n"
            "// CIA World Factbook JSON (CC0). Licenses in app/src/main/assets/licenses/.\n"
            "// Fields per row (tab-separated): name, iso2, iso3, iso-numeric, capital,\n"
            "// population (-1 missing), currency code, currency name, continent, region,\n"
            "// languages, area km2 (-1 missing), dialing code, independence, national dish.\n"
            "package com.ema.assistant\n"
            "\n"
            "internal object EmaCountryFactsData {\n"
            "    val ROWS: List<String> = listOf(\n"
            f"{payload}\n"
            "    )\n"
            "}\n",
            encoding="utf-8",
        )

        OUT_LICENSES.mkdir(parents=True, exist_ok=True)
        license_sources = [
            (next(cj_root.glob("**/LICENSE")), "country-json-LICENSE.txt"),
            (next(cdl_root.glob("**/LICENSE.txt")), "country-data-list-LICENSE.txt"),
            (next(fb_root.glob("**/LICENSE.md")), "factbook-CC0-LICENSE.md"),
        ]
        for source, name in license_sources:
            (OUT_LICENSES / name).write_bytes(source.read_bytes())

        print(f"Generated {len(ordered)} rows ({overlaid} factbook overlays, "
              f"{len(extras)} extras: {', '.join(n for n, _ in extras)}).")
        if unmatched:
            print("Unmatched factbook entries:", ", ".join(n for n, _ in unmatched))


if __name__ == "__main__":
    main(sys.argv)
