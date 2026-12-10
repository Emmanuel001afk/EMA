#!/usr/bin/env python3
"""Build EMA's offline city and country time-zone tables.

Sources (SHA-pinned npm tarballs):
- all-the-cities@3.1.0 (MIT) - populated places derived from GeoNames
  (CC BY 4.0, credited in the generated notice file)
- tz-lookup@6.1.25 (CC0) - latitude/longitude to IANA time zone
- countries-and-timezones@3.11.0 (MIT) - country to IANA time zones

Selection: every place with population >= 50,000 plus national (PPLC) and
first-order administrative (PPLA) capitals, deduplicated by normalised name
(highest population wins). The legacy 31-city map from EmaReasoningKnowledge
is embedded below and forced onto the output so existing answers never change.

Requires node on PATH (tz-lookup and countries-and-timezones are JavaScript).
Usage: python3 tools/build_timezone_tables.py all-the-cities.tgz tz-lookup.tgz countries-and-timezones.tgz
"""
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tarfile
import tempfile
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_KT = ROOT / "app/src/main/java/com/ema/assistant/EmaTimezoneData.kt"
LICENSES = ROOT / "app/src/main/assets/licenses"
MIN_POPULATION = 50_000
CAPITAL_FEATURES = {"PPLC", "PPLA"}
EXPECTED_SHA256 = [
    "9f482772ce7754c1d44bc66d7d52154bcb891c1efe457212a5fa07fb19e0d8be",  # all-the-cities-3.1.0.tgz
    "9318cefa7a1e75f9c00f73b1457bceafb75e3e648b391be3951bc762f2ea3421",  # tz-lookup-6.1.25.tgz
    "bd83aed8547bdea7f5f92e26e7f020599cdc9c166367375acc1ed40bb2891591",  # countries-and-timezones-3.11.0.tgz
]

# The pre-expansion table from EmaReasoningKnowledge. Values are forced onto
# the generated rows so the world clock keeps answering exactly as before.
LEGACY_CITIES = {
    "lagos": "Africa/Lagos", "abuja": "Africa/Lagos", "accra": "Africa/Accra",
    "nairobi": "Africa/Nairobi", "cairo": "Africa/Cairo", "johannesburg": "Africa/Johannesburg",
    "london": "Europe/London", "paris": "Europe/Paris", "berlin": "Europe/Berlin",
    "rome": "Europe/Rome", "madrid": "Europe/Madrid", "moscow": "Europe/Moscow",
    "new york": "America/New_York", "los angeles": "America/Los_Angeles", "chicago": "America/Chicago",
    "toronto": "America/Toronto", "vancouver": "America/Vancouver", "sao paulo": "America/Sao_Paulo",
    "dubai": "Asia/Dubai", "riyadh": "Asia/Riyadh", "mumbai": "Asia/Kolkata", "delhi": "Asia/Kolkata",
    "singapore": "Asia/Singapore", "tokyo": "Asia/Tokyo", "seoul": "Asia/Seoul",
    "beijing": "Asia/Shanghai", "hong kong": "Asia/Hong_Kong", "sydney": "Australia/Sydney",
    "melbourne": "Australia/Melbourne", "auckland": "Pacific/Auckland", "honolulu": "Pacific/Honolulu",
}

# Spoken renames -> the normalised GeoNames key they resolve to.
ALIASES = {
    "new york": "new york city",
    "nyc": "new york city",
    "peking": "beijing",
    "bombay": "mumbai",
    "calcutta": "kolkata",
    "saigon": "ho chi minh city",
    "st petersburg": "saint petersburg",
    "st louis": "st. louis",
}

# Spoken country names -> the normalised countries-and-timezones key.
COUNTRY_ALIASES = {
    "united states": "united states of america",
    "usa": "united states of america",
    "us": "united states of america",
    "america": "united states of america",
    "uk": "united kingdom",
    "britain": "united kingdom",
    "great britain": "united kingdom",
    "uae": "united arab emirates",
    "czech republic": "czechia",
    "drc": "democratic republic of the congo",
    "dr congo": "democratic republic of the congo",
    "congo": "republic of the congo",
    "burma": "myanmar",
    "holland": "netherlands",
    "turkey": "turkiye",
    "vatican": "holy see",
    "vatican city": "holy see",
    "nauru": "naoero",
    "cape verde": "cabo verde",
    "swaziland": "eswatini",
    "macedonia": "north macedonia",
    "east timor": "timor leste",
    "sao tome": "sao tome and principe",
}


def normalize_place(name: str) -> str:
    """Mirror of EmaReasoningKnowledge.normalizePlace: lowercase, strip
    combining marks and apostrophes, drop characters outside [a-z0-9 .-],
    collapse whitespace, trim separators, drop a leading 'the '."""
    text = unicodedata.normalize("NFD", name.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("'", "").replace("\u2018", "").replace("\u2019", "")
    text = re.sub(r"[^a-z0-9 .\-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -.")
    if text.startswith("the "):
        text = text[4:].strip()
    return text


def read_varint(buf: bytes, pos: int):
    result = shift = 0
    while True:
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def read_svarint(buf: bytes, pos: int):
    value, pos = read_varint(buf, pos)
    return (value >> 1) ^ -(value & 1), pos


def decode_cities(path: pathlib.Path) -> list:
    """Decode all-the-cities' cities.pbf (length-prefixed raw messages)."""
    buf = path.read_bytes()
    pos, cities, last_lon, last_lat = 0, [], 0, 0
    while pos < len(buf):
        length, pos = read_varint(buf, pos)
        end = pos + length
        city = {"name": "", "country": "", "feature": "", "pop": 0, "lon": 0.0, "lat": 0.0}
        while pos < end:
            tag, pos = read_varint(buf, pos)
            field = tag >> 3
            if field in (2, 3, 4, 5, 6, 7, 8):
                size, pos = read_varint(buf, pos)
                text = buf[pos:pos + size].decode("utf-8")
                pos += size
                if field == 2:
                    city["name"] = text
                elif field == 3:
                    city["country"] = text
                elif field == 7:
                    city["feature"] = text
            elif field in (1, 10, 11):
                value, pos = read_svarint(buf, pos)
                if field == 10:
                    last_lon += value
                    city["lon"] = last_lon / 1e5
                elif field == 11:
                    last_lat += value
                    city["lat"] = last_lat / 1e5
            elif field == 9:
                city["pop"], pos = read_varint(buf, pos)
            else:
                raise SystemExit(f"Unexpected cities.pbf field {field}")
        cities.append(city)
    return cities


def select_cities(cities: list) -> dict:
    selected = [
        c for c in cities
        if c["pop"] >= MIN_POPULATION or c["feature"] in CAPITAL_FEATURES
    ]
    by_key = {}
    for city in selected:
        key = normalize_place(city["name"])
        if not key:
            continue
        if key not in by_key or city["pop"] > by_key[key]["pop"]:
            by_key[key] = city
    return by_key


def run_node(script: str, *args: str) -> str:
    result = subprocess.run(
        ["node", "-e", script, *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SystemExit(f"node failed: {result.stderr.strip()}")
    return result.stdout


def tz_lookup(coords: list, tz_js: pathlib.Path, work: pathlib.Path) -> list:
    script = (
        "const tz = require(process.argv[1]);"
        "const coords = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));"
        "const out = coords.map(([lat, lon]) => { try { return tz(lat, lon); } catch (e) { return null; } });"
        "process.stdout.write(JSON.stringify(out));"
    )
    coords_file = work / "coords.json"
    coords_file.write_text(json.dumps(coords))
    return json.loads(run_node(script, str(tz_js), str(coords_file)))


def country_zones(index_js: pathlib.Path) -> dict:
    script = (
        "const m = require(process.argv[1]);"
        "const all = m.getAllCountries();"
        "const out = {};"
        "for (const c of Object.values(all)) if (c.timezones && c.timezones.length) out[c.name] = c.timezones;"
        "process.stdout.write(JSON.stringify(out));"
    )
    return json.loads(run_node(script, str(index_js)))


def kotlin_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def kotlin_chunks(rows: list, per_chunk: int = 150) -> str:
    """Raw triple-quoted string chunks.

    A single listOf(...) would exceed the JVM's 64 KB method limit at this
    scale, and one string constant cannot exceed 64 KB of UTF-8, so rows are
    packed into newline-terminated raw-string chunks that the object joins and
    splits at runtime. Data contains no '$' or '\"\"\"' (enforced by key/zone
    validation below), so raw strings are safe.
    """
    blocks = []
    for index in range(0, len(rows), per_chunk):
        block = "\n".join(rows[index:index + per_chunk]) + "\n"
        blocks.append('        """' + block + '"""')
    return ",\n".join(blocks)


def write_kotlin(city_rows: dict, country_rows: dict) -> None:
    city_lines = [f"{key}\t{city_rows[key]}" for key in sorted(city_rows)]
    country_lines = [f"{key}\t{country_rows[key]}" for key in sorted(country_rows)]
    for line in city_lines + country_lines:
        if '"' in line or "$" in line:
            raise SystemExit(f"Unsafe character in generated row: {line!r}")
    template = """// GENERATED by tools/build_timezone_tables.py - do not edit.
// Sources: all-the-cities@3.1.0 (MIT, derived from GeoNames CC BY 4.0),
// tz-lookup@6.1.25 (CC0), countries-and-timezones@3.11.0 (MIT).
// Licenses and the GeoNames notice are in app/src/main/assets/licenses/.
// Rows are "normalised name<TAB>IANA zone[,zone...]", one per line;
// chunks keep every JVM method and string constant within size limits.
internal object EmaTimezoneData {
    private val CITY_CHUNKS: List<String> = listOf(
%(cities)s
    )

    private val COUNTRY_CHUNKS: List<String> = listOf(
%(countries)s
    )

    /** Lowercase normalised place -> IANA time zone, one row per line. */
    val CITIES: List<String> by lazy {
        CITY_CHUNKS.joinToString("").lines().filter { it.isNotEmpty() }
    }

    /** Lowercase normalised country name -> its IANA zones (comma-separated). */
    val COUNTRIES: List<String> by lazy {
        COUNTRY_CHUNKS.joinToString("").lines().filter { it.isNotEmpty() }
    }
}
"""
    text = template % {
        "cities": kotlin_chunks(city_lines),
        "countries": kotlin_chunks(country_lines),
    }
    OUT_KT.write_text(text, encoding="utf-8")


def write_licenses(license_bytes: dict) -> None:
    LICENSES.mkdir(parents=True, exist_ok=True)
    for target, payload in license_bytes.items():
        (LICENSES / target).write_bytes(payload)
    (LICENSES / "GEONAMES-NOTICE.txt").write_text(
        "This product includes GeoNames data (https://www.geonames.org/) "
        "licensed under the Creative Commons Attribution 4.0 International "
        "License (https://creativecommons.org/licenses/by/4.0/), via the "
        "all-the-cities npm package.\n",
        encoding="utf-8",
    )


def main(argv: list) -> None:
    if len(argv) != 4:
        raise SystemExit(__doc__)
    sources = [pathlib.Path(arg) for arg in argv[1:]]
    for source, expected in zip(sources, EXPECTED_SHA256):
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest != expected:
            raise SystemExit(f"Unexpected SHA-256 for {source.name}: {digest}")

    with tempfile.TemporaryDirectory() as tmp:
        work = pathlib.Path(tmp)
        for index, source in enumerate(sources):
            target = work / f"src{index}"
            target.mkdir()
            with tarfile.open(source) as archive:
                archive.extractall(
                    target,
                    members=[m for m in archive.getmembers() if m.isfile()],
                )
        pbf = next(work.rglob("cities.pbf"))
        tz_js = next(work.rglob("tz.js"))
        index_js = next(work.rglob("dist/index.js"))
        license_bytes = {
            "all-the-cities-LICENSE.txt": (pbf.parent / "LICENSE").read_bytes(),
            "tz-lookup-LICENSE.txt": (tz_js.parent / "LICENSE").read_bytes(),
            "countries-and-timezones-LICENSE.txt": (index_js.parent.parent / "LICENSE").read_bytes(),
        }

        by_key = select_cities(decode_cities(pbf))
        keys = sorted(by_key)
        zones = tz_lookup([[by_key[k]["lat"], by_key[k]["lon"]] for k in keys], tz_js, work)
        city_rows = {}
        fallbacks = 0
        for key, zone in zip(keys, zones):
            if zone:
                city_rows[key] = zone
            else:
                fallbacks += 1
        # Spoken aliases copy their target's zone.
        for alias, target in ALIASES.items():
            if target in city_rows:
                city_rows[alias] = city_rows[target]
        # Legacy zones are authoritative.
        for key, zone in LEGACY_CITIES.items():
            if key not in city_rows:
                raise SystemExit(f"Legacy city missing from selection: {key}")
            if city_rows[key] != zone:
                print(f"note: tz-lookup gave {city_rows[key]} for {key}; forcing legacy {zone}")
            city_rows[key] = zone

        countries = country_zones(index_js)
        country_rows = {}
        for name, zones_list in countries.items():
            key = normalize_place(name)
            if key:
                country_rows[key] = ",".join(zones_list)
        for alias, target in COUNTRY_ALIASES.items():
            if target in country_rows:
                country_rows[alias] = country_rows[target]

    for key, zone in city_rows.items():
        if "/" not in zone:
            raise SystemExit(f"implausible zone for {key}: {zone}")
    for key, zone_text in country_rows.items():
        for zone in zone_text.split(","):
            if "/" not in zone:
                raise SystemExit(f"implausible country zone for {key}: {zone}")

    write_kotlin(city_rows, country_rows)
    write_licenses(license_bytes)
    multi = sum(1 for z in country_rows.values() if "," in z)
    print(
        f"Generated {len(city_rows):,} city rows and {len(country_rows):,} country rows "
        f"({multi} multi-zone countries, {fallbacks} coordinate lookups skipped, "
        f"{len(LEGACY_CITIES)} legacy zones forced)."
    )


if __name__ == "__main__":
    main(sys.argv)
