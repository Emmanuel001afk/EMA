"""Tests for the in-repo NLU engine: bundled model, probe accuracy,
abstention, slot extraction, canonical re-parse routing, and the safety
rule that questions never authorise device actions."""

import gzip
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "desktop" / "windows"))

from ema_windows import nlu  # noqa: E402
from ema_windows.core import parse, _canonical_for  # noqa: E402

MODEL_PATH = (pathlib.Path(__file__).resolve().parents[1] / "desktop" / "windows" /
              "resources" / "knowledge" / "nlu_model.json.gz")

# (utterance, expected label) - in-domain paraphrases a user would say.
PROBES = [
    ("open notepad please", "action:open_app"),
    ("turn off the wifi", "action:wifi_toggle"),
    ("what is the capital of ghana", "knowledge:capital_of"),
    ("how many countries are in africa", "knowledge:country_count"),
    ("check the volume", "action:volume_status"),
    ("good morning", "chat:greeting"),
    ("bye for now", "chat:farewell"),
    ("thank you so much", "chat:thanks"),
    ("tell me a joke", "chat:joke"),
    ("who are you", "chat:identity"),
    ("i am bored", "chat:mood_bored"),
    ("set a timer for 5 minutes", "action:timer_set"),
    ("open the printer settings", "action:settings"),
    ("explain llm", "chat:tech_question"),
    ("search the web for flights to lagos", "action:search_web"),
    ("what is 20 percent of 15", "knowledge:math_percent"),
]

ACTION_KINDS = {
    "toggle", "open", "settings", "wifi_connect", "timer", "cancel_timer",
    "type", "web", "click", "scroll", "brightness", "volume", "find_app",
    "apps", "autostart", "guided_setting", "inspect", "speech_status",
    "device_status",
}


class ModelBundleTests(unittest.TestCase):
    def test_model_is_bundled_and_loads(self):
        self.assertTrue(MODEL_PATH.is_file(), "trained model must be bundled")
        with gzip.open(MODEL_PATH, "rt", encoding="utf-8") as handle:
            model = json.load(handle)
        self.assertGreaterEqual(len(model["labels"]), 50)
        self.assertIn("min_score", model)
        self.assertIn("threshold", model)
        self.assertTrue(nlu.load_model())

    def test_model_has_no_external_dependencies(self):
        # The engine is pure stdlib: no ML frameworks, no network.
        for name in ("json", "gzip", "re", "math"):
            self.assertIn(name, sys.modules)
        source = pathlib.Path(nlu.__file__).read_text(encoding="utf-8")
        for banned in ("torch", "tensorflow", "sklearn", "onnx", "numpy",
                       "requests", "urllib", "openai", "transformers"):
            self.assertNotIn(banned, source)


class ProbeAccuracyTests(unittest.TestCase):
    def test_probe_accuracy_at_least_80_percent(self):
        hits = 0
        misses = []
        for text, expected in PROBES:
            result = nlu.classify(text)
            got = result[0] if result else None
            if got == expected:
                hits += 1
            else:
                misses.append((text, expected, got))
        accuracy = hits / len(PROBES)
        self.assertGreaterEqual(
            accuracy, 0.80,
            f"probe accuracy {accuracy:.2f} below 0.80; misses={misses}")

    def test_abstains_when_unsure(self):
        self.assertIsNone(nlu.classify(""))
        self.assertIsNone(nlu.classify("   "))
        self.assertIsNone(nlu.classify("asdf qwer zxcv plugh"))
        self.assertIsNone(nlu.classify("xqz jlbv wtmr fgsd"))

    def test_slots_are_extracted(self):
        label, _confidence, slots = nlu.classify("turn brightness to 55")
        self.assertEqual(label, "action:brightness_set")
        self.assertEqual(slots.get("value"), 55)
        label, _confidence, slots = nlu.classify("open the printer settings")
        self.assertEqual(label, "action:settings")
        self.assertEqual(slots.get("feature"), "printer")


class RoutingTests(unittest.TestCase):
    def test_paraphrase_routes_through_canonical_parse(self):
        # Not matched by the deterministic rules; only NLU can route it.
        intent = parse("connect me to home wifi")
        self.assertEqual(intent.kind, "wifi_connect")
        self.assertIn("home", intent.target)

    def test_chat_label_uses_variant_lists(self):
        intent = parse("text my friend")
        self.assertEqual(intent.kind, "chat")
        self.assertTrue(intent.target)

    def test_knowledge_paraphrase_answers(self):
        intent = parse("how many countries are in africa")
        self.assertEqual(intent.kind, "knowledge")
        self.assertIn("countr", intent.target.lower())

    def test_canonical_for_incomplete_slots_returns_none(self):
        self.assertIsNone(_canonical_for("action:volume_set", {}))
        self.assertIsNone(_canonical_for("knowledge:define", {}))
        self.assertIsNone(_canonical_for("chat:greeting", {}))

    def test_depth_guard_terminates(self):
        # Re-entry through canonical forms must not recurse forever.
        for text in ("check the volume", "explain llm", "turn off the wifi"):
            intent = parse(text)
            self.assertNotEqual(intent.kind, "unsupported")


class SafetyTests(unittest.TestCase):
    def test_questions_never_authorise_actions(self):
        questions = [
            "can i turn on wifi?",
            "could i open the settings?",
            "should i disable the wifi?",
            "is it possible to mute the sound?",
            "can i set a timer for 5 minutes?",
        ]
        for text in questions:
            intent = parse(text)
            self.assertNotIn(
                intent.kind, ACTION_KINDS,
                f"question {text!r} produced action kind {intent.kind!r}")

    def test_gibberish_stays_unsupported(self):
        intent = parse("asdf qwer zxcv plugh")
        self.assertEqual(intent.kind, "unsupported")


if __name__ == "__main__":
    unittest.main()
