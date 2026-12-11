"""Offline knowledge for the Windows desktop shell.

Pure Python plus bundled data files: calendar arithmetic, calculations, the
world clock, country facts and the offline dictionary. This mirrors the
Android knowledge chain (EmaKnowledge -> EmaReasoningKnowledge ->
EmaCountryFacts -> EmaLanguageReference) so both platforms answer from the
same bundled open data with the same honest wording. No network, no AI.
"""
from __future__ import annotations

import gzip
import json
import math
import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# --------------------------------------------------------------- shared fmt

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]

WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "thousand": 1000, "million": 1000000,
}


def fmt(v: float) -> str:
    """Mirror of EmaKnowledge.fmt: integers with thousands separators, else 6 decimals trimmed."""
    if abs(v - round(v)) < 1e-9 and abs(v) < 1e15:
        return f"{int(round(v)):,}"
    return f"{v:.6f}".rstrip("0").rstrip(".")


def _resources() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "resources"


# --------------------------------------------------------------- dates

def _describe(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS_EN[d.month - 1]} {d.year}"


def _next_occurrence(month: int, day: int, today: date) -> date:
    try:
        candidate = date(today.year, month, day)
    except ValueError:
        raise
    return date(today.year + 1, month, day) if candidate < today else candidate


def _parse_date(text: str, today: date) -> date | None:
    t = text.strip()
    if t.startswith("the "):
        t = t[4:].strip()
    fixed = {
        "today": today,
        "tomorrow": date(today.year, today.month, today.day).__class__.fromordinal(today.toordinal() + 1),
        "yesterday": date.fromordinal(today.toordinal() - 1),
    }
    if t in fixed:
        return fixed[t]
    holidays = {
        "christmas": (12, 25), "christmas day": (12, 25),
        "new year": (1, 1), "new year's day": (1, 1), "new years day": (1, 1), "new year's": (1, 1),
        "valentine's day": (2, 14), "valentines day": (2, 14),
        "halloween": (10, 31),
    }
    if t in holidays:
        month, day = holidays[t]
        return _next_occurrence(month, day, today)
    match = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]+)(?:\s+(\d{4}))?", t)
    if match:
        month = _month_index(match.group(2))
        if month is None:
            return None
        day = int(match.group(1))
        try:
            if match.group(3):
                return date(int(match.group(3)), month, day)
            return _next_occurrence(month, day, today)
        except ValueError:
            return None
    match = re.fullmatch(r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", t)
    if match:
        month = _month_index(match.group(1))
        if month is None:
            return None
        day = int(match.group(2))
        try:
            if match.group(3):
                return date(int(match.group(3)), month, day)
            return _next_occurrence(month, day, today)
        except ValueError:
            return None
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    return None


def _month_index(prefix: str) -> int | None:
    for index, name in enumerate(MONTHS):
        if name.startswith(prefix[:3]):
            return index + 1
    return None


def _add_units(today: date, amount: int, unit: str) -> date:
    if unit.startswith("day"):
        from datetime import timedelta
        return today + timedelta(days=amount)
    if unit.startswith("week"):
        from datetime import timedelta
        return today + timedelta(weeks=amount)
    if unit.startswith("month"):
        month_index = today.month - 1 + amount
        year = today.year + month_index // 12
        month = month_index % 12 + 1
        day = min(today.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                              31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
        return date(year, month, day)
    year = today.year + amount
    try:
        return date(year, today.month, today.day)
    except ValueError:
        return date(year, today.month, 28)


def _date_answer(s: str, today: date | None = None) -> str | None:
    today = today or date.today()
    match = re.fullmatch(r"how many (days|weeks) (?:are there )?(?:until|till|to|before) (.+)", s)
    if match:
        target = _parse_date(match.group(2), today)
        if target is None:
            return None
        days = (target - today).days
        if days == 0:
            return "That's today."
        if match.group(1) == "weeks":
            return f"{fmt(days / 7.0)} weeks until {_describe(target)}."
        label = "day" if days == 1 else "days"
        return f"{days} {label} until {_describe(target)}."
    match = re.fullmatch(
        r"(?:what(?:'s| is| will be)? (?:the date|the day|day)|what date is it) in (\d+|[a-z]+) "
        r"(days?|weeks?|months?|years?)(?: from (?:now|today))?", s)
    if match:
        amount_raw = match.group(1)
        amount = int(amount_raw) if amount_raw.isdigit() else WORD_NUMBERS.get(amount_raw)
        if amount is None:
            return None
        return f"It will be {_describe(_add_units(today, amount, match.group(2)))}."
    match = re.fullmatch(r"what day (?:of the week )?(?:is|was|will be|will) (.+?)(?: be| fall on| fall)?", s)
    if match:
        phrase = match.group(1)
        if phrase.startswith("it "):
            phrase = phrase[3:]
        phrase = phrase.strip()
        if phrase in {"it", "today"}:
            return f"Today is {_describe(today)}."
        target = _parse_date(phrase, today)
        if target is None:
            return None
        return (f"{target.day} {MONTHS_EN[target.month - 1]} {target.year} is a "
                f"{WEEKDAYS[target.weekday()]}.")
    match = re.fullmatch(r"(?:what(?:'s| is) )?(?:the )?date (?:of )?(next|this) "
                         r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday)", s)
    if match:
        wanted = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].index(match.group(2))
        # Walk from tomorrow like Kotlin: "this Friday" is the coming Friday;
        # "next Friday" skips a week when the coming one is still in the
        # current Monday-Sunday week.
        target = date.fromordinal(today.toordinal() + 1)
        while target.weekday() != wanted:
            target = date.fromordinal(target.toordinal() + 1)
        if match.group(1) == "next" and \
                target.toordinal() - target.weekday() == today.toordinal() - today.weekday():
            target = date.fromordinal(target.toordinal() + 7)
        return f"{match.group(1).capitalize()} {match.group(2).capitalize()} is {_describe(target)}."
    match = re.fullmatch(r"is (\d{4}) a leap year", s)
    if match:
        year = int(match.group(1))
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return f"Yes, {year} is a leap year." if leap else f"No, {year} is not a leap year."
    if s in {"what's the date", "what is the date", "today's date", "whats the date",
             "what day is it", "what's today's date", "what is today's date"}:
        return f"Today is {_describe(today)}."
    return None


# --------------------------------------------------------------- math

_EXPR_WORD_OPS = [
    ("multiplied by", "*"), ("times", "*"), ("x", "*"), ("into", "*"),
    ("divided by", "/"), ("over", "/"), ("plus", "+"), ("add", "+"), ("and", "+"),
    ("minus", "-"), ("subtract", "-"), ("less", "-"),
    ("to the power of", "^"), ("raised to", "^"), ("power", "^"),
    ("squared", "^2"), ("cubed", "^3"), ("square root of", "\u221a"), ("root of", "\u221a"), ("sqrt", "\u221a"),
    ("percent", "%"), ("factorial", "!"), ("modulo", "%%"), ("mod", "%%"),
]


def _to_expression(s: str) -> str | None:
    e = f" {s} "
    for word, number in sorted(WORD_NUMBERS.items(), key=lambda item: -len(item[0])):
        e = re.sub(rf"(?<=\s){word}(?=\s)", str(number), e)
    for word, op in _EXPR_WORD_OPS:
        e = re.sub(rf"(?<=[\s\d]){re.escape(word)}(?=[\s\d(])", f" {op} ", e)
    e = e.replace("\u00d7", "*").replace("\u00f7", "/").replace("\u2212", "-")
    e = re.sub(r"\s+", "", e)
    e = re.sub(r"(\d+(?:\.\d+)?)%(?!%)", r"(\1/100)", e)
    e = e.replace("%%", "%")
    if re.fullmatch(r"[\d.+\-*/^()\u221a!%]+", e):
        return e
    return None


class _Parser:
    """Mirror of EmaKnowledge.Parser: recursive descent over the normalised string."""

    def __init__(self, s: str):
        self.s = s
        self.i = 0

    def parse(self) -> float:
        value = self.expr()
        if self.i != len(self.s):
            raise ValueError("trailing input")
        return value

    def expr(self) -> float:
        value = self.term()
        while self.i < len(self.s) and self.s[self.i] in "+-":
            op = self.s[self.i]
            self.i += 1
            right = self.term()
            value = value + right if op == "+" else value - right
        return value

    def term(self) -> float:
        value = self.power()
        while self.i < len(self.s) and self.s[self.i] in "*/%":
            op = self.s[self.i]
            self.i += 1
            right = self.power()
            if op == "*":
                value *= right
            elif op == "/":
                value /= right
            else:
                value %= right
        return value

    def power(self) -> float:
        base = self.unary()
        if self.i < len(self.s) and self.s[self.i] == "^":
            self.i += 1
            return base ** self.power()
        return base

    def unary(self) -> float:
        if self.i < len(self.s) and self.s[self.i] == "-":
            self.i += 1
            return -self.unary()
        if self.i < len(self.s) and self.s[self.i] == "+":
            self.i += 1
            return self.unary()
        if self.i < len(self.s) and self.s[self.i] == "\u221a":
            self.i += 1
            try:
                return math.sqrt(self.unary())
            except ValueError:
                # Kotlin's sqrt(-1) is NaN, which answers "no real answer".
                return math.nan
        return self.postfix()

    def postfix(self) -> float:
        value = self.atom()
        while self.i < len(self.s) and self.s[self.i] == "!":
            self.i += 1
            if value < 0 or value > 170 or value != math.floor(value):
                raise ValueError("factorial domain")
            result = 1.0
            for n in range(2, int(value) + 1):
                result *= n
            value = result
        return value

    def atom(self) -> float:
        if self.i < len(self.s) and self.s[self.i] == "(":
            self.i += 1
            value = self.expr()
            if self.i >= len(self.s) or self.s[self.i] != ")":
                raise ValueError("missing parenthesis")
            self.i += 1
            return value
        start = self.i
        while self.i < len(self.s) and (self.s[self.i].isdigit() or self.s[self.i] == "."):
            self.i += 1
        if start == self.i:
            raise ValueError("expected number")
        return float(self.s[start:self.i])


def _math_answer(s: str) -> str | None:
    # Mirror of EmaKnowledge.calculate's input normalisation.
    s = re.sub(r"^(?:what(?:'s| is)|calculate|compute|work out|how much is|tell me|solve|evaluate)\s+", "", s)
    s = re.sub(r"^(?:the\s+)?(?:answer|result) (?:to|of)\s+", "", s)
    s = re.sub(r"^the\s+", "", s)
    s = s.replace(",", "").strip()
    if not s:
        return None
    match = re.fullmatch(r"([\d.]+)\s*(?:%|percent|per cent)\s+of\s+([\d.]+)", s)
    if match:
        p, v = float(match.group(1)), float(match.group(2))
        return f"{fmt(p)}% of {fmt(v)} is {fmt(p / 100 * v)}."
    match = re.fullmatch(
        r"(?:what percent(?:age)? is\s+([\d.]+)\s+of\s+([\d.]+)|([\d.]+) is what percent(?:age)? of ([\d.]+))", s)
    if match:
        a = float(match.group(1) or match.group(3))
        b = float(match.group(2) or match.group(4))
        if b == 0.0:
            return "I can't compute a percentage of zero."
        return f"{fmt(a)} is {fmt(a / b * 100)}% of {fmt(b)}."
    match = re.fullmatch(r"(increase|decrease|reduce)\s+([\d.]+)\s+by\s+([\d.]+)\s*(?:%|percent)", s)
    if match:
        v, p = float(match.group(2)), float(match.group(3))
        increased = match.group(1) == "increase"
        result = v * (1 + p / 100) if increased else v * (1 - p / 100)
        label = "increased" if increased else "reduced"
        return f"{fmt(v)} {label} by {fmt(p)}% is {fmt(result)}."
    expr = _to_expression(s)
    if expr is None:
        return None
    if not any(ch.isdigit() for ch in expr) or (
            not any(ch in "+-*/^\u221a!%" for ch in expr) and "sqrt" not in expr):
        return None
    try:
        value = _Parser(expr).parse()
    except ZeroDivisionError:
        return "That result is undefined."
    except ValueError:
        return None
    except (OverflowError, math.DomainError):
        return "That calculation has no real answer."
    if math.isnan(value):
        return "That calculation has no real answer."
    if math.isinf(value):
        return "That result is undefined."
    pretty = re.sub(r"\s+", " ", s).strip()
    return f"{pretty} = {fmt(value)}."


# --------------------------------------------------------------- self + conversions

def _self_answer(s: str) -> str | None:
    """EmaIdentity answers, with Windows wording (this build has no optional AI service)."""
    if re.fullmatch(r"^(?:who|what) are you$|^what(?:'s| is) your name$|^introduce yourself$", s):
        return ("I'm EMA, an assistant that runs on this computer. I understand requests "
                "with on-device logic, control Windows apps, and check the result before I report it.")
    if re.fullmatch(r"^(?:do you|does ema) (?:need|use|require) (?:the )?internet|"
                    r"^are you (?:online|offline)$|^do you work offline$", s):
        return ("Desktop control, files, calculations, conversions, timers, alarms and the "
                "offline knowledge brain work without the internet. Only questions that need "
                "outside information, such as news or weather, need a connection.")
    if re.fullmatch(r"^are you (?:an? )?(?:ai|robot|chatgpt|human|person|llm)", s):
        return ("I'm EMA. My understanding and computer actions come from deterministic logic "
                "built into this app, not from a chat model.")
    return None


_UNITS: dict = {}
for _names, _dim, _factor in [
    (["mm", "millimeter", "millimeters", "millimetre", "millimetres"], "length", 0.001),
    (["cm", "centimeter", "centimeters", "centimetre", "centimetres"], "length", 0.01),
    (["m", "meter", "meters", "metre", "metres"], "length", 1.0),
    (["km", "kilometer", "kilometers", "kilometre", "kilometres", "kms"], "length", 1000.0),
    (["in", "inch", "inches"], "length", 0.0254),
    (["ft", "foot", "feet"], "length", 0.3048),
    (["yd", "yard", "yards"], "length", 0.9144),
    (["mi", "mile", "miles"], "length", 1609.344),
    (["mg", "milligram", "milligrams"], "mass", 0.001),
    (["g", "gram", "grams"], "mass", 1.0),
    (["kg", "kilo", "kilos", "kilogram", "kilograms"], "mass", 1000.0),
    (["lb", "lbs", "pound", "pounds"], "mass", 453.59237),
    (["oz", "ounce", "ounces"], "mass", 28.349523125),
    (["stone", "stones"], "mass", 6350.29318),
    (["ml", "milliliter", "milliliters", "millilitre", "millilitres"], "volume", 0.001),
    (["l", "liter", "liters", "litre", "litres"], "volume", 1.0),
    (["gallon", "gallons", "gal"], "volume", 3.785411784),
    (["cup", "cups"], "volume", 0.2365882365),
    (["second", "seconds", "sec", "secs"], "time", 1.0),
    (["minute", "minutes", "min", "mins"], "time", 60.0),
    (["hour", "hours", "hr", "hrs"], "time", 3600.0),
    (["day", "days"], "time", 86400.0),
    (["week", "weeks"], "time", 604800.0),
    (["kb", "kilobyte", "kilobytes"], "data", 1024.0),
    (["mb", "megabyte", "megabytes"], "data", 1024.0 * 1024),
    (["gb", "gigabyte", "gigabytes"], "data", 1024.0 * 1024 * 1024),
    (["tb", "terabyte", "terabytes"], "data", 1024.0 * 1024 * 1024 * 1024),
    (["kmh", "kph", "km/h"], "speed", 1000.0 / 3600),
    (["mph"], "speed", 1609.344 / 3600),
]:
    for _name in _names:
        _UNITS[_name] = (_dim, _factor)

_TEMPS = {
    "c": "C", "celsius": "C", "centigrade": "C", "degrees celsius": "C",
    "f": "F", "fahrenheit": "F", "degrees fahrenheit": "F",
    "k": "K", "kelvin": "K",
}


def _round_half_up(v: float, digits: int) -> float:
    scale = 10 ** digits
    return math.floor(v * scale + 0.5) / scale


def _round2(v: float) -> float:
    return _round_half_up(v, 2)


def _round4(v: float) -> float:
    return _round_half_up(v, 2) if abs(v) >= 1 else _round_half_up(v, 4)


def _convert_values(value: float, from_raw: str, to_raw: str) -> str | None:
    source, target = from_raw.strip(), to_raw.strip()
    tf, tt = _TEMPS.get(source), _TEMPS.get(target)
    if tf is not None and tt is not None:
        celsius = value if tf == "C" else (value - 32) * 5 / 9 if tf == "F" else value - 273.15
        result = celsius if tt == "C" else celsius * 9 / 5 + 32 if tt == "F" else celsius + 273.15
        return f"{fmt(value)}\u00b0{tf} is {fmt(_round2(result))}\u00b0{tt}."
    uf = _UNITS.get(source)
    ut = _UNITS.get(target)
    if uf is None or ut is None:
        return None
    if uf[0] != ut[0]:
        return f"I can't convert {source} to {target}: one is {uf[0]} and the other is {ut[0]}."
    result = value * uf[1] / ut[1]
    return f"{fmt(value)} {source} is {fmt(_round4(result))} {target}."


def _convert_answer(s: str) -> str | None:
    cleaned = s.replace(",", "").replace("degrees ", "").replace("degree ", "").replace("\u00b0", " ")
    match = re.search(
        r"(?:^|\b)(?:convert\s+|what(?:'s| is)\s+|how much is\s+)?(-?[\d.]+)\s*"
        r"([a-z/]+(?:\s[a-z]+)?)\s+(?:to|in|into|as)\s+([a-z/]+)$", cleaned)
    if match:
        try:
            value = float(match.group(1))
        except ValueError:
            return None
        return _convert_values(value, match.group(2).strip(), match.group(3).strip())
    match = re.fullmatch(
        r"how many\s+([a-z/]+)\s+(?:are\s+)?(?:in|is|are)\s+(-?[\d.]+)\s*([a-z/]+)", cleaned)
    if match:
        try:
            value = float(match.group(2))
        except ValueError:
            return None
        return _convert_values(value, match.group(3), match.group(1))
    return None


# --------------------------------------------------------------- world clock

def _normalize_place(raw: str) -> str:
    """Mirror of EmaReasoningKnowledge.normalizePlace (timezone tables)."""
    text = unicodedata.normalize("NFD", raw.strip().lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("'", "").replace("\u2018", "").replace("\u2019", "")
    text = re.sub(r"[^a-z0-9 .\-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -.")
    if text.startswith("the "):
        text = text[4:].strip()
    return text


def _title_place(place: str) -> str:
    return " ".join(word[:1].upper() + word[1:] for word in place.split(" "))


def _load_timezones() -> dict:
    path = _resources() / "knowledge" / "timezones.json"
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _format_offset(delta) -> str:
    total = int(delta.total_seconds())
    if total == 0:
        return "Z"
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    return f"{sign}{total // 3600:02d}:{(total % 3600) // 60:02d}"


def _time_answer(s: str, now: datetime | None = None) -> str | None:
    now = now or datetime.now().astimezone()
    match = re.fullmatch(r"(?:(?:what(?:'s| is) the )?time|what time is it) in ([\w .'\u2019-]+)", s)
    if match:
        place = _normalize_place(match.group(1))
        if not place:
            return None
        data = _load_timezones()
        zone = data["cities"].get(place)
        if zone is None:
            zones = data["countries"].get(place)
            if zones is not None:
                parts = zones.split(",")
                if len(parts) == 1:
                    zone = parts[0]
                else:
                    return f"{_title_place(place)} spans several time zones; ask for a city instead."
        if zone is None:
            return f"I don't have an offline timezone mapping for {place}. Specify a supported city."
        try:
            zoned = now.astimezone(ZoneInfo(zone))
        except Exception:
            return f"I don't have an offline timezone mapping for {place}. Specify a supported city."
        stamp = (f"{zoned.hour:02d}:{zoned.minute:02d}, {WEEKDAYS[zoned.weekday()]} "
                 f"{zoned.day} {MONTHS_EN[zoned.month - 1]} {zoned.year}")
        return f"In {_title_place(place)}, it is {stamp} ({_format_offset(zoned.utcoffset())})."
    if s in {"what time is it", "what's the time", "what is the time", "current time", "the time"}:
        return (f"It is {now.hour:02d}:{now.minute:02d} on "
                f"{WEEKDAYS[now.weekday()]}, {now.day} {MONTHS_EN[now.month - 1]} {now.year}.")
    return None


# --------------------------------------------------------------- country facts

_COUNTRIES_CACHE: list | None = None


def _load_country_rows() -> list:
    global _COUNTRIES_CACHE
    if _COUNTRIES_CACHE is None:
        path = _resources() / "knowledge" / "countries.json"
        with open(path, encoding="utf-8") as handle:
            _COUNTRIES_CACHE = json.load(handle)["rows"]
    return _COUNTRIES_CACHE


class _Country:
    __slots__ = ("name", "iso2", "iso3", "iso_numeric", "capitals", "population",
                 "currency_code", "currency_name", "continent", "region", "languages",
                 "area_km2", "dial", "independence", "dish")

    def __init__(self, fields: list):
        (self.name, self.iso2, self.iso3, self.iso_numeric, capitals, population,
         self.currency_code, self.currency_name, self.continent, self.region, languages,
         area, self.dial, self.independence, self.dish) = fields
        self.capitals = [part.strip() for part in capitals.split(";") if part.strip()]
        self.population = int(population)
        self.languages = [part.strip() for part in languages.split(",") if part.strip()]
        self.area_km2 = float(area)


def _normalize_country(raw: str) -> str:
    """Mirror of EmaCountryFacts.normalize."""
    text = unicodedata.normalize("NFD", raw.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("\u2019", "'").replace("'", "")
    text = re.sub(r"[\-\u2013\u2014]", " ", text)
    text = re.sub(r"[.,()\[\]]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text.startswith("the "):
        text = text[4:].strip()
    return text


_COUNTRY_ALIASES = {
    "usa": "United States", "u s": "United States", "u s a": "United States",
    "united states of america": "United States",
    "uk": "United Kingdom", "britain": "United Kingdom", "great britain": "United Kingdom",
    "uae": "United Arab Emirates",
    "burma": "Myanmar", "swaziland": "Eswatini", "macedonia": "North Macedonia",
    "czechia": "Czech Republic",
    "ivory coast": "Ivory Coast", "cote divoire": "Ivory Coast", "cote d ivoire": "Ivory Coast",
    "drc": "The Democratic Republic of Congo", "dr congo": "The Democratic Republic of Congo",
    "democratic republic of the congo": "The Democratic Republic of Congo",
    "fiji": "Fiji Islands",
    "vatican": "Holy See (Vatican City State)", "vatican city": "Holy See (Vatican City State)",
    "east timor": "Timor-Leste",
    "turkiye": "Turkey", "holland": "Netherlands",
    "russian federation": "Russia", "viet nam": "Vietnam",
    "republic of ireland": "Ireland",
    "antigua": "Antigua and Barbuda",
    "st kitts": "Saint Kitts and Nevis", "st kitts and nevis": "Saint Kitts and Nevis",
    "st lucia": "Saint Lucia",
    "st vincent": "Saint Vincent and the Grenadines",
    "st vincent and the grenadines": "Saint Vincent and the Grenadines",
    "bosnia": "Bosnia and Herzegovina",
    "trinidad": "Trinidad and Tobago",
    "sao tome": "Sao Tome and Principe",
}
_CONTINENT_ALIASES = {"australia": "oceania"}
_WORLD_SUBJECTS = {"world", "earth", "globe", "planet"}


def _country_tables() -> dict:
    countries = [_Country(fields) for fields in _load_country_rows()]
    by_name: dict[str, _Country] = {}
    for country in countries:
        by_name.setdefault(_normalize_country(country.name), country)
    by_capital: dict[str, tuple] = {}
    for country in countries:
        for segment in country.capitals:
            by_capital.setdefault(_normalize_country(segment), (country, segment))
            for part in segment.split(","):
                key = _normalize_country(part)
                if len(key) >= 3:
                    by_capital.setdefault(key, (country, part.strip()))
    return {"countries": countries, "by_name": by_name, "by_capital": by_capital}


def _lookup_country(raw: str, tables: dict) -> _Country | None:
    key = _normalize_country(raw)
    country = tables["by_name"].get(key)
    if country is not None:
        return country
    target = _COUNTRY_ALIASES.get(key)
    if target is None:
        return None
    return tables["by_name"].get(_normalize_country(target))


def _join_natural(items: list) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + " and " + items[-1]


def _miss(field: str, name: str) -> str:
    return f"I don't have {field} for {name} in my offline country data."


def _format_population(n: int) -> str:
    if n >= 1_000_000_000:
        return f"about {n / 1_000_000_000:.1f} billion"
    if n >= 1_000_000:
        return f"about {n / 1_000_000:.1f} million"
    if n >= 10_000:
        return f"about {((n + 500) // 1000) * 1000:,}"
    return f"{n:,}"


def _format_square_km(km2: float) -> str:
    if km2 == math.floor(km2):
        return f"{km2:,.0f}"
    return f"{km2:.1f}"


def _format_square_miles(km2: float) -> str:
    miles = km2 * 0.386102
    if miles >= 10:
        return f"{miles:,.0f}"
    return f"{miles:.1f}"


def _format_currency(country: _Country) -> str:
    code, name = country.currency_code, country.currency_name
    if code and name:
        return f"{country.name} uses the {name} ({code})."
    if code:
        return f"{country.name} uses {code}."
    if name:
        return f"{country.name} uses the {name}."
    return _miss("a currency", country.name)


def _format_location(country: _Country) -> str:
    if not country.continent:
        return f"{country.name} is in my offline country data."
    if country.region:
        return f"{country.name} is in {country.continent} ({country.region})."
    return f"{country.name} is in {country.continent}."


def _country_answer(s: str) -> str | None:
    if not s or len(s) > 200:
        return None
    tables = _country_tables()

    def subject(match: re.Match) -> str | None:
        return match.group(1)

    # Order mirrors EmaCountryFacts.RULES.
    match = re.fullmatch(r"(?:what(?:'s| is) the )?(largest|smallest|most populous|most populated|biggest) country(?: in the world)?", s)
    if match:
        return _aggregate(match.group(1), tables)
    match = re.fullmatch(r"(?:which|what) country is the (largest|smallest|most populous|most populated|biggest)(?: in the world)?", s)
    if match:
        return _aggregate(match.group(1), tables)
    match = re.fullmatch(r"(?:what|which) country is (.+) in", s)
    if match:
        return _reverse_capital(match.group(1), tables)
    match = re.fullmatch(r"(?:what|which) country(?:'s)? capital is (.+)", s)
    if match:
        return _reverse_capital(match.group(1), tables)
    match = re.fullmatch(r"(?:what|which) country(?:'s)? (?:uses|use) (?:the )?(.+)", s)
    if match:
        return _reverse_currency(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the |the )?capital(?: city)? of (.+)", s)
    if match:
        return _capital(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) (?:the )?)?(.+?)'s? capital(?: city)?", s)
    if match:
        return _capital(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the |the )?population of (.+)", s)
    if match:
        return _population(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) (?:the )?)?(.+?)'s? population", s)
    if match:
        return _population(match.group(1), tables)
    match = re.fullmatch(r"how many people live in (.+)", s)
    if match:
        return _population(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the |the )?(?:currency(?: code)? of|money of) (.+)", s)
    if match:
        return _currency(match.group(1), tables)
    match = re.fullmatch(r"what currency does (.+) use", s)
    if match:
        return _currency(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) (?:the )?)?(.+?)'s? currency", s)
    if match:
        return _currency(match.group(1), tables)
    match = re.fullmatch(r"(?:where is|where's) (.+?)(?: located)?", s)
    if match:
        return _location(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the |the )?continent of (.+)", s)
    if match:
        return _location(match.group(1), tables)
    match = re.fullmatch(r"what(?:'s| is| are)?(?: the)? (?:official )?languages? (?:of|spoken in) (.+)", s)
    if match:
        return _languages(match.group(1), tables)
    match = re.fullmatch(r"what languages? (?:are )?(?:spoken )?(?:in|of) (.+)", s)
    if match:
        return _languages(match.group(1), tables)
    match = re.fullmatch(r"what languages? does (.+) speak", s)
    if match:
        return _languages(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the )?iso(?: code)? (?:of|for) (.+)", s)
    if match:
        return _iso_codes(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the )?(?:alpha[- ]?[23]|numeric) code (?:of|for) (.+)", s)
    if match:
        return _iso_codes(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the )?abbreviation (?:code )?(?:of|for) (.+)", s)
    if match:
        return _iso_codes(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) the )?(?:dialing|dial|calling|phone|telephone|country) (?:code|prefix) (?:of|for) (.+)", s)
    if match:
        return _dialing(match.group(1), tables)
    match = re.fullmatch(r"how (?:big|large) is (.+)", s)
    if match:
        return _area(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is)|tell me) the (?:area|size|land area) of (.+)", s)
    if match:
        return _area(match.group(1), tables)
    match = re.fullmatch(r"(?:area|size) of (.+)", s)
    if match:
        return _area(match.group(1), tables)
    match = re.fullmatch(r"how many countries (?:are )?(?:in|on) (.+)", s)
    if match:
        return _count(match.group(1), tables)
    match = re.fullmatch(r"how many countries are there in (.+)", s)
    if match:
        return _count(match.group(1), tables)
    match = re.fullmatch(r"how many countries (?:are there|exist)(?: in the world)?", s)
    if match:
        return _total(tables)
    match = re.fullmatch(r"when did (.+) (?:gain|declare|get|win) independence", s)
    if match:
        return _independence(match.group(1), tables)
    match = re.fullmatch(r"when was (.+) independent", s)
    if match:
        return _independence(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) (?:the )?independence (?:date|year|day) of (.+))", s)
    if match:
        return _independence(match.group(2), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) (?:the )?national dish(?:es)? of (.+))", s)
    if match:
        return _dish(match.group(1), tables)
    match = re.fullmatch(r"(?:what(?:'s| is) (?:the )?)?(.+?)'s? national dish(?:es)?", s)
    if match:
        return _dish(match.group(2), tables)
    match = re.fullmatch(r"is (.+) a country", s)
    if match:
        return _is_country(match.group(1), tables)
    return None


def _capital(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    if not country.capitals:
        return _miss("a capital", country.name)
    text = _join_natural(country.capitals)
    if text.endswith("."):
        return f"The capital of {country.name} is {text}"
    return f"The capital of {country.name} is {text}."


def _population(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    value = country.population
    if value < 0:
        return _miss("a population", country.name)
    if value == 0:
        return f"{country.name} has no permanent population (from EMA's bundled country data)."
    return f"The population of {country.name} is {_format_population(value)} (from EMA's bundled country data)."


def _currency(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    return _format_currency(country)


def _location(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is not None:
        return _format_location(country)
    found = tables["by_capital"].get(_normalize_country(subject))
    if found is not None:
        country, display = found
        return f"{display} is in {country.name}."
    return None


def _languages(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    if not country.languages:
        return _miss("language data", country.name)
    if len(country.languages) <= 6:
        shown = _join_natural(country.languages)
    else:
        shown = f"{_join_natural(country.languages[:5])} and {len(country.languages) - 5} more"
    return f"Languages spoken in {country.name} include {shown}."


def _iso_codes(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    parts = []
    if country.iso2:
        parts.append(f"{country.iso2} (alpha-2)")
    if country.iso3:
        parts.append(f"{country.iso3} (alpha-3)")
    if country.iso_numeric:
        parts.append(f"{country.iso_numeric} (numeric)")
    if not parts:
        return _miss("ISO codes", country.name)
    return f"The ISO codes for {country.name} are {_join_natural(parts)}."


def _dialing(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    if not country.dial:
        return _miss("a dialing code", country.name)
    return f"The dialing code for {country.name} is +{country.dial}."


def _area(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    if country.area_km2 < 0:
        return _miss("an area", country.name)
    return (f"{country.name} covers {_format_square_km(country.area_km2)} km\u00b2 "
            f"(about {_format_square_miles(country.area_km2)} sq mi).")


def _count(subject: str, tables: dict) -> str | None:
    key = _normalize_country(subject)
    if key in _WORLD_SUBJECTS:
        return _total(tables)
    wanted = _CONTINENT_ALIASES.get(key, key)
    match = next((c for c in tables["countries"] if _normalize_country(c.continent) == wanted), None)
    if match is None:
        return None
    count = sum(1 for c in tables["countries"] if _normalize_country(c.continent) == _normalize_country(match.continent))
    return f"My offline data lists {count} countries and territories in {match.continent}."


def _total(tables: dict) -> str:
    return f"My offline data lists {len(tables['countries'])} countries and territories."


def _aggregate(kind: str, tables: dict) -> str | None:
    countries = tables["countries"]
    if kind in {"largest", "biggest"}:
        pool = [c for c in countries if c.area_km2 > 0]
        if not pool:
            return None
        best = max(pool, key=lambda c: c.area_km2)
        return f"The largest country in my offline data is {best.name}, at {_format_square_km(best.area_km2)} km\u00b2."
    if kind == "smallest":
        pool = [c for c in countries if c.area_km2 > 0]
        if not pool:
            return None
        best = min(pool, key=lambda c: c.area_km2)
        return f"The smallest country in my offline data is {best.name}, at {_format_square_km(best.area_km2)} km\u00b2."
    pool = [c for c in countries if c.population > 0]
    if not pool:
        return None
    best = max(pool, key=lambda c: c.population)
    return f"The most populous country in my offline data is {best.name}, at {_format_population(best.population)} people."


def _independence(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    value = country.independence
    if not value:
        return _miss("an independence date", country.name)
    if re.fullmatch(r"\d{3,4}", value):
        return f"{country.name} became independent in {value}."
    return f"{country.name} gained independence on {value}."


def _dish(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    dish = country.dish
    if not dish:
        return _miss("a national dish", country.name)
    if dish.lower().startswith("no officially"):
        return f"{country.name} has no officially announced national dish."
    if ", " in dish:
        parts = [part.strip() for part in dish.split(",") if part.strip()]
        listed = parts[:5] if len(parts) > 6 else parts
        tail = f"and {len(parts) - 5} more" if len(parts) > 6 else None
        body = f"{_join_natural(listed)} {tail}" if tail else _join_natural(listed)
        return f"The national dishes of {country.name} include {body}."
    return f"The national dish of {country.name} is {dish}."


def _is_country(subject: str, tables: dict) -> str | None:
    country = _lookup_country(subject, tables)
    if country is None:
        return None
    if country.continent:
        return f"Yes, {country.name} is a country in {country.continent}."
    return f"Yes, {country.name} is in my offline country data."


def _reverse_capital(subject: str, tables: dict) -> str | None:
    found = tables["by_capital"].get(_normalize_country(subject))
    if found is not None:
        country, display = found
        return f"{display} is the capital of {country.name}."
    country = _lookup_country(subject, tables)
    if country is not None:
        return _format_location(country)
    return None


def _reverse_currency(subject: str, tables: dict) -> str | None:
    wanted = subject.strip()
    if wanted.startswith("the "):
        wanted = wanted[4:].strip()
    if len(wanted) < 3:
        return None
    matches = sorted(
        (c for c in tables["countries"]
         if wanted.lower() in c.currency_name.lower()
         or (c.currency_code and c.currency_code.lower() == wanted.lower())),
        key=lambda c: c.name)
    if not matches:
        return None
    if len(matches) == 1:
        return _format_currency(matches[0])
    names = [c.name for c in matches]
    if len(names) <= 3:
        listed = _join_natural(names)
    else:
        listed = f"{_join_natural(names[:3])} and {len(names) - 3} more"
    return f"Several countries in my offline data use the {wanted}: {listed}."


# --------------------------------------------------------------- dictionary

def _wordnet_dir() -> Path | None:
    root = _resources() / "wordnet"
    if root.is_dir():
        return root
    repo = Path(__file__).resolve().parents[3] / "app" / "src" / "main" / "assets" / "wordnet"
    return repo if repo.is_dir() else None


_WORDS_CACHE: set | None = None
_MODERN_CACHE: dict | None = None


def _words() -> set:
    """SCOWL wordlist (115k words) for existence checks."""
    global _WORDS_CACHE
    if _WORDS_CACHE is None:
        try:
            with gzip.open(_resources() / "knowledge" / "words.txt.gz", "rt", encoding="utf-8") as handle:
                _WORDS_CACHE = {line.strip() for line in handle if line.strip()}
        except (OSError, FileNotFoundError):
            _WORDS_CACHE = set()
    return _WORDS_CACHE


def _modern_terms() -> dict:
    """Hand-curated definitions for modern terms WordNet 3.0 predates."""
    global _MODERN_CACHE
    if _MODERN_CACHE is None:
        try:
            with open(_resources() / "knowledge" / "modern_terms.json", encoding="utf-8") as handle:
                _MODERN_CACHE = json.load(handle)
        except (OSError, FileNotFoundError, ValueError):
            _MODERN_CACHE = {}
    return _MODERN_CACHE


def _edit_distance_within(a: str, b: str, limit: int) -> int:
    """Levenshtein distance, capped at `limit` (returns limit+1 when exceeded)."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        best = i
        for j, char_b in enumerate(b, 1):
            cost = 0 if char_a == char_b else 1
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            current.append(value)
            best = min(best, value)
        if best > limit:
            return limit + 1
        previous = current
    return previous[-1]


def _suggest(term: str, limit: int = 3) -> list:
    """Closest definable words from the same WordNet bucket."""
    found = []
    try:
        with _open_bucket(_bucket(term)) as handle:
            for line in handle:
                word = line.split("\t", 1)[0]
                if word == term:
                    continue
                distance = _edit_distance_within(term, word, 2)
                if distance <= 2:
                    found.append((distance, abs(len(word) - len(term)), word))
    except (FileNotFoundError, OSError):
        return []
    found.sort()
    return [word for _, _, word in found[:limit]]


def _bucket(term: str) -> str:
    first = term[:1]
    return first if first.isascii() and first.isalpha() and first.islower() else "other"


def _open_bucket(name: str):
    directory = _wordnet_dir()
    if directory is None:
        raise FileNotFoundError("offline dictionary assets are not bundled")
    return gzip.open(directory / f"{name}.tsv.gz", "rt", encoding="utf-8")


def _find_entries(term: str) -> list:
    matches = []
    try:
        with _open_bucket(_bucket(term)) as handle:
            for line in handle:
                if line.split("\t", 1)[0] == term:
                    fields = line.rstrip("\n").split("\t")
                    if len(fields) >= 3:
                        matches.append((fields[1], fields[2:]))
    except (FileNotFoundError, OSError):
        return []
    return matches


def _format_definition(term: str, entries: list) -> str:
    if not entries:
        return (f"I couldn't find an exact offline dictionary entry for {term}. "
                "Try its base form or a more specific phrase.")
    total = sum(len(senses) for _, senses in entries)
    selected = [(pos, sense) for pos, senses in entries for sense in senses[:2]][:6]
    text = (f"WordNet 3.0 and modern-English meanings for {term} "
            "(context can change which meaning applies):\n")
    text += "\n".join(f"{index + 1}. {pos}: {sense}" for index, (pos, sense) in enumerate(selected))
    if total > len(selected):
        text += f"\nShowing {len(selected)} of {total} recorded senses."
    return text


_SUFFIX_RULES = {
    "noun": [("s", ""), ("ses", "s"), ("xes", "x"), ("zes", "z"), ("ches", "ch"), ("shes", "sh"),
             ("men", "man"), ("ies", "y")],
    "verb": [("s", ""), ("ies", "y"), ("es", "e"), ("es", ""), ("ed", "e"), ("ed", ""),
             ("ing", "e"), ("ing", "")],
    "adjective": [("er", ""), ("er", "e"), ("est", ""), ("est", "e")],
}


def _possible_forms(term: str) -> list:
    if " " in term or not 3 <= len(term) <= 80:
        return []
    candidates: list[tuple[str, str]] = []
    exception_parts: set[str] = set()
    try:
        with _open_bucket("exceptions") as handle:
            for line in handle:
                if line.split("\t", 1)[0] == term:
                    fields = line.rstrip("\n").split("\t")
                    if len(fields) >= 3:
                        exception_parts.add(fields[1])
                        for base in fields[2:6]:
                            if (base, fields[1]) not in candidates:
                                candidates.append((base, fields[1]))
    except (FileNotFoundError, OSError):
        return []
    for part, endings in _SUFFIX_RULES.items():
        if part in exception_parts:
            continue
        for suffix, replacement in endings:
            if term.endswith(suffix) and len(term) > len(suffix) + 1:
                form = term[:len(term) - len(suffix)] + replacement
                if (form, part) not in candidates:
                    candidates.append((form, part))
    wanted = [form for form in candidates if form[0] != term][:24]
    found = {}
    by_bucket: dict[str, list] = {}
    for word, part in wanted:
        by_bucket.setdefault(_bucket(word), []).append((word, part))
    for name, forms in by_bucket.items():
        wanted_set = set(forms)
        try:
            with _open_bucket(name) as handle:
                for line in handle:
                    first = line.find("\t")
                    if first > 0:
                        second = line.find("\t", first + 1)
                        if second > first:
                            key = (line[:first], line[first + 1:second])
                            if key in wanted_set:
                                found[key] = (key[1], line[second + 1:].rstrip("\n").split("\t"))
        except (FileNotFoundError, OSError):
            continue
    return [(word, part, found[(word, part)]) for word, part in wanted if (word, part) in found][:4]


def _format_with_forms(term: str, entries: list, forms: list) -> str:
    if not forms:
        return _format_definition(term, entries)
    exact = "No exact entry for %s." % term if not entries else _format_definition(term, entries)
    suggestions = "\n".join(f"{word} ({part}): {senses[0]}" for word, part, (_, senses) in forms)
    return f"{exact}\nPossible base forms (context is needed to choose):\n{suggestions}"


class _FakeTermMatch:
    """Minimal match-like wrapper so the 'X definition' phrasing reuses group(1)."""

    def __init__(self, term: str):
        self._term = term

    def group(self, index: int) -> str | None:
        return self._term if index == 1 else None


def _reference_answer(raw: str) -> str | None:
    text = raw.strip().rstrip("?!. ").strip()
    if not text:
        return None
    if re.fullmatch(r"(?i)(?:the |say the |what is the |what's the )?alphabet", text):
        return "The English alphabet has 26 letters: " + ", ".join(chr(c) for c in range(ord("A"), ord("Z") + 1)) + "."
    if re.search(r"(?i) in (?:the )?sentence\s*:\s*\S", text):
        # Sentence-sense scoring is Android-only for now; do not guess.
        return None
    match = re.fullmatch(r"(?i)(?:spell|how do (?:i|you) spell|how is .+? spelled)(?:\s+(.+))?", text)
    if match:
        value = (match.group(1) or "").strip()
        if not value:
            alt = re.fullmatch(r"(?i)how is (.+?) spelled", text)
            value = alt.group(1).strip() if alt else ""
        word = value.strip().strip("\"'\u201c\u201d")
        if not word:
            return "Tell me the word you want me to spell."
        if len(word) > 160 or not re.fullmatch(r"[\w\u0300-\u036f]+(?:['\u2019\-][\w\u0300-\u036f]+)*", word, re.UNICODE):
            return "Give me one word to spell, with letters and optional hyphens or apostrophes."
        return f"{word} is spelled {', '.join(word)}."
    match = re.fullmatch(r"(?i)how many letters (?:are )?(?:in|does) (.+?)(?: have)?", text)
    if match:
        content = match.group(1).strip()
        if not content or len(content) > 160:
            return "Give me text of at most 160 characters to count."
        count = sum(1 for ch in content if ch.isalpha())
        plural = "is 1 letter" if count == 1 else f"are {count} letters"
        return (f"There {plural} in {content}. "
                "Spaces, punctuation and numbers are not counted.")
    match = re.fullmatch(
        r"(?i)(?:define|definition of|meaning of|what is the meaning of|what does|"
        r"what(?:'s| is) (?:the )?definition of|tell me (?:the )?definition of|"
        r"what(?:'s| is) (?:the )?meaning of)\s+(.+?)"
        r"(?:\s+mean(?:ing)?(?: for me)?| for me)?$", text)
    if match is None:
        match = re.fullmatch(r"(?i)(.+?) (?:definition|meaning)(?: for me)?", text)
        if match:
            match = _FakeTermMatch(match.group(1))
    if match:
        lowered = text.lower()
        if lowered.startswith("what does ") and not re.search(r"\s+mean(?:ing)?$", lowered):
            return None
        term = re.sub(r"\s+", " ", match.group(1).strip().strip("\"'\u201c\u201d")).lower()
        if len(term) > 160 or not re.fullmatch(r"[\w\u0300-\u036f' \u2019.\-]+", term, re.UNICODE) or len(term.split(" ")) > 5:
            return "Give me a word or short phrase to define, not a whole sentence."
        if not term or term in {"it", "this", "that", "these", "those"}:
            return "Which word or phrase do you mean? Please say it explicitly."
        directory = _wordnet_dir()
        if directory is None:
            return "The offline dictionary is not available in this build."
        entries = _find_entries(term)
        forms = _possible_forms(term)
        if entries or forms:
            return _format_with_forms(term, entries, forms)
        modern = _modern_terms().get(term)
        if modern:
            return f"{term} (modern usage): {modern}"
        if term in _words():
            return (f"{term} is a word in my offline wordlist (SCOWL, 115,000+ entries), "
                    "but I don't have a definition for it in WordNet 3.0.")
        suggestions = _suggest(term)
        if suggestions:
            return (f"I couldn't find an exact offline dictionary entry for {term}. "
                    "Did you mean: " + ", ".join(suggestions) + "?")
        return (f"I couldn't find an exact offline dictionary entry for {term}. "
                "Try its base form or a more specific phrase.")
    return None


# --------------------------------------------------------------- dispatcher

def answer(text: str, today: date | None = None, now: datetime | None = None) -> str | None:
    """Return an offline answer for the whole utterance, or None so the
    request falls through to the grounded-action layer (honest unsupported)."""
    if not text or len(text) > 16000:
        return None
    raw = text.strip().replace("\u2019", "'")
    low = re.sub(r"\s+", " ", raw.rstrip("?!. ").strip().lower())
    if not low:
        return None
    self_result = _self_answer(low)
    if self_result is not None:
        return self_result
    convert_result = _convert_answer(low)
    if convert_result is not None:
        return convert_result
    date_result = _date_answer(low, today)
    if date_result is not None:
        return date_result
    math_result = _math_answer(low)
    if math_result is not None:
        return math_result
    time_result = _time_answer(low, now)
    if time_result is not None:
        return time_result
    country_result = _country_answer(low)
    if country_result is not None:
        return country_result
    return _reference_answer(raw)
