"""Offline knowledge brain: calendar, math, world clock, country facts,
dictionary. Expected strings are pinned from the Android knowledge tests so
both platforms answer with the same wording."""
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ema_windows.knowledge import answer  # noqa: E402

TODAY = date(2026, 12, 10)          # Thursday, pinned so date tests are stable
NOW = datetime(2027, 1, 7, 12, 0, tzinfo=timezone.utc)


class CountryFactsTest(unittest.TestCase):
    def test_capital_pins(self):
        self.assertEqual(answer("what is the capital of ghana"), "The capital of Ghana is Accra.")
        self.assertEqual(answer("capital of united states"), "The capital of United States is Washington, D.C.")

    def test_currency_pin(self):
        self.assertEqual(answer("what currency does japan use"), "Japan uses the Japanese Yen (JPY).")

    def test_location_and_reverse_capital(self):
        self.assertEqual(answer("where is ghana"), "Ghana is in Africa (Western Africa).")
        self.assertEqual(answer("where is accra"), "Accra is in Ghana.")

    def test_dialing_and_independence(self):
        self.assertEqual(answer("what is the dialing code for ghana"), "The dialing code for Ghana is +233.")
        self.assertEqual(answer("when did ghana gain independence"),
                         "Ghana gained independence on 6 March 1957.")
        self.assertEqual(answer("when did france gain independence"),
                         "France became independent in 843.")

    def test_national_dish(self):
        self.assertEqual(answer("what is the national dish of nigeria"),
                         "The national dish of Nigeria is Jollof rice.")

    def test_aggregates_and_counts(self):
        self.assertEqual(answer("what is the largest country in the world"),
                         "The largest country in my offline data is Russia, at 17,075,400 km².")
        self.assertEqual(answer("how many countries are there"),
                         "My offline data lists 253 countries and territories.")
        self.assertEqual(answer("how many countries are in africa"),
                         "My offline data lists 59 countries and territories in Africa.")

    def test_languages_iso_and_is_country(self):
        self.assertEqual(answer("what language does france speak"),
                         "Languages spoken in France include Arabic, French, Italian, Portuguese, Spanish and Turkish.")
        self.assertEqual(answer("what is the iso code for ghana"),
                         "The ISO codes for Ghana are GH (alpha-2), GHA (alpha-3) and 288 (numeric).")
        self.assertEqual(answer("is ghana a country"), "Yes, Ghana is a country in Africa.")

    def test_zero_population_is_honest(self):
        self.assertEqual(answer("what is the population of bouvet island"),
                         "Bouvet Island has no permanent population (from EMA's bundled country data).")

    def test_burma_alias(self):
        # Burma is an alias for Myanmar, whose data lists two capitals.
        self.assertEqual(answer("capital of burma"),
                         "The capital of Myanmar is Rangoon and Nay Pyi Taw.")


class MathTest(unittest.TestCase):
    def test_percent_of(self):
        self.assertEqual(answer("15% of 2400"), "15% of 2,400 is 360.")
        self.assertEqual(answer("what is 15% of 2400"), "15% of 2,400 is 360.")

    def test_what_percent(self):
        self.assertEqual(answer("what percent is 30 of 120"), "30 is 25% of 120.")
        self.assertEqual(answer("what percent is 30 of 0"), "I can't compute a percentage of zero.")

    def test_increase_decrease(self):
        self.assertEqual(answer("increase 200 by 15%"), "200 increased by 15% is 230.")
        self.assertEqual(answer("decrease 80 by 10%"), "80 reduced by 10% is 72.")

    def test_expression(self):
        self.assertEqual(answer("12 * 7"), "12 * 7 = 84.")
        self.assertEqual(answer("5 + 3 * 2"), "5 + 3 * 2 = 11.")
        self.assertEqual(answer("the answer to 2+2"), "2+2 = 4.")

    def test_zero_division_is_undefined(self):
        self.assertEqual(answer("1/0"), "That result is undefined.")

    def test_word_numbers(self):
        # Kotlin's pretty() echoes the (stripped) input wording, not the expression.
        self.assertEqual(answer("what is ten plus five"), "ten plus five = 15.")

    def test_non_math_is_not_claimed(self):
        self.assertIsNone(answer("open notepad tomorrow"))


class DateTest(unittest.TestCase):
    def test_day_of_week(self):
        self.assertEqual(answer("what day is 1 january 2027", today=TODAY),
                         "1 January 2027 is a Friday.")

    def test_leap_year(self):
        self.assertEqual(answer("is 2028 a leap year", today=TODAY), "Yes, 2028 is a leap year.")
        self.assertEqual(answer("is 2100 a leap year", today=TODAY), "No, 2100 is not a leap year.")

    def test_today_and_days_until(self):
        self.assertEqual(answer("what's the date", today=TODAY), "Today is Thursday, 10 December 2026.")
        self.assertEqual(answer("how many days until christmas", today=TODAY),
                         "15 days until Friday, 25 December 2026.")
        self.assertEqual(answer("how many days until today", today=TODAY), "That's today.")

    def test_next_and_this_weekday(self):
        self.assertEqual(answer("date of next friday", today=TODAY),
                         "Next Friday is Friday, 18 December 2026.")
        self.assertEqual(answer("date of this friday", today=TODAY),
                         "This Friday is Friday, 11 December 2026.")

    def test_relative_date(self):
        self.assertEqual(answer("what's the date in 5 days", today=TODAY),
                         "It will be Tuesday, 15 December 2026.")


class WorldClockTest(unittest.TestCase):
    def test_city_answers(self):
        self.assertIn("In London, it is 12:00, Thursday 7 January 2027 (Z).",
                      answer("time in london", now=NOW))
        self.assertIn("In Lagos, it is 13:00", answer("time in lagos", now=NOW))
        self.assertIn("In Kano", answer("what time is it in kano", now=NOW))

    def test_country_and_multi_zone(self):
        self.assertIn("In Nigeria, it is 13:00", answer("time in nigeria", now=NOW))
        self.assertIn("United States spans several time zones",
                      answer("time in united states", now=NOW))

    def test_miss_is_honest(self):
        self.assertIn("I don't have an offline timezone mapping for narnia",
                      answer("time in narnia", now=NOW))

    def test_real_town_still_resolves(self):
        # Atlantis is a real South African town in the >=50k city table.
        self.assertIn("Atlantis", answer("time in atlantis", now=NOW))

    def test_bare_local_time(self):
        self.assertEqual(answer("what time is it", now=NOW),
                         "It is 12:00 on Thursday, 7 January 2027.")


class ConversionAndSelfTest(unittest.TestCase):
    def test_length_conversion(self):
        self.assertEqual(answer("convert 5 km to miles"), "5 km is 3.11 miles.")

    def test_temperature_conversion(self):
        self.assertEqual(answer("what is 100 degrees celsius in fahrenheit"),
                         "100°C is 212°F.")

    def test_dimension_mismatch_is_explained(self):
        self.assertEqual(answer("convert 3 km to kg"),
                         "I can't convert km to kg: one is length and the other is mass.")

    def test_how_many_units(self):
        self.assertEqual(answer("how many minutes are in 2 hours"), "2 hours is 120 minutes.")

    def test_self_answers_are_desktop_honest(self):
        identity = answer("who are you")
        self.assertIn("runs on this computer", identity)
        self.assertNotIn("this phone", identity)
        self.assertIn("not from a chat model", answer("are you an ai"))
        offline = answer("do you work offline")
        self.assertIn("without the internet", offline)


class DictionaryTest(unittest.TestCase):
    def test_define_podcast(self):
        text = answer("what does podcast mean")
        self.assertIn("WordNet 3.0 and modern-English meanings for podcast", text)
        self.assertIn("context can change which meaning applies", text)

    def test_spell_and_count(self):
        self.assertEqual(answer("spell EMA"), "EMA is spelled E, M, A.")
        self.assertIn("There are 10 letters in hello world",
                      answer("how many letters are in hello world"))

    def test_alphabet(self):
        self.assertTrue(answer("what is the alphabet").startswith("The English alphabet has 26 letters:"))

    def test_unknown_word_is_honest(self):
        self.assertIn("I couldn't find an exact offline dictionary entry for zzzqqq",
                      answer("define zzzqqq"))

    def test_possible_forms(self):
        text = answer("define tables")
        self.assertIn("Possible base forms", text)
        self.assertIn("table (noun)", text)

    def test_sentence_context_is_not_guessed(self):
        self.assertIsNone(answer("what is the meaning of bank in sentence: I sat on the bank"))

    def test_more_ask_forms_reach_the_dictionary(self):
        self.assertIn("WordNet 3.0", answer("define wifi"))
        self.assertIn("WordNet 3.0", answer("wifi definition"))
        self.assertIn("WordNet 3.0", answer("tell me the definition of router"))
        self.assertIn("WordNet 3.0", answer("what is the definition of encryption"))

    def test_misses_suggest_closest_real_words(self):
        self.assertIn("Did you mean", answer("define tabl"))
        self.assertIn("Did you mean", answer("define phormi"))

    def test_word_without_definition_is_stated_honestly(self):
        # Not in WordNet, but present in the bundled SCOWL wordlist.
        text = answer("define zzznotawordxyz")
        self.assertIn("couldn't find", text)

    def test_modern_terms_supplement(self):
        text = answer("define wifi router")
        self.assertIn("modern usage", text)


class DispatcherGuardTest(unittest.TestCase):
    """Questions must never fall through to an action or invent an answer."""

    def test_action_phrases_stay_unanswered_by_knowledge(self):
        for phrase in ("how do I open Notepad", "can you send messages",
                       "is wifi on", "what is Bluetooth"):
            self.assertIsNone(answer(phrase), phrase)

    def test_empty_and_huge_inputs(self):
        self.assertIsNone(answer(""))
        self.assertIsNone(answer("x" * 20000))

    def test_parse_routes_knowledge_and_keeps_actions_first(self):
        from ema_windows.core import parse
        intent = parse("what is the capital of Ghana")
        self.assertEqual(intent.kind, "knowledge")
        self.assertEqual(intent.target, "The capital of Ghana is Accra.")
        # Actions are parsed before the knowledge fallback.
        self.assertEqual(parse("open Notepad").kind, "open")
        # Guard phrases from test_core never become action intents.
        action_kinds = {"open", "click", "type", "scroll", "web", "settings",
                        "guided_setting", "volume", "brightness", "toggle", "wifi_connect"}
        for phrase in ("how do I open Notepad", "can you send messages",
                       "is wifi on", "what is Bluetooth"):
            self.assertNotIn(parse(phrase).kind, action_kinds, phrase)


class DataSyncTest(unittest.TestCase):
    """The committed JSON tables must match the Kotlin sources byte for byte."""

    def test_timezones_json_matches_kotlin(self):
        import json
        import sys as _sys
        root = Path(__file__).resolve().parents[3]
        _sys.path.insert(0, str(root / "tools"))
        import export_desktop_knowledge as exporter
        expected = exporter.export_timezones()
        actual = json.loads((root / "desktop/windows/resources/knowledge/timezones.json").read_text("utf-8"))
        self.assertEqual(expected, actual)

    def test_countries_json_matches_kotlin(self):
        import json
        import sys as _sys
        root = Path(__file__).resolve().parents[3]
        _sys.path.insert(0, str(root / "tools"))
        import export_desktop_knowledge as exporter
        expected = exporter.export_countries()
        actual = json.loads((root / "desktop/windows/resources/knowledge/countries.json").read_text("utf-8"))
        self.assertEqual(expected, actual)


if __name__ == "__main__":
    unittest.main()
