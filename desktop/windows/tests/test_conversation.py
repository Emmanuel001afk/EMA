"""Conversational application layer: EMA must reply like a digital assistant
for social remarks, capability questions, live-information requests and
out-of-trajectory asks - never a bare "not available" - while questions stay
read-only (no action intents)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ema_windows.core import parse  # noqa: E402
from ema_windows.conversation import FALLBACK, reply  # noqa: E402

ACTION_KINDS = {"open", "click", "type", "scroll", "web", "settings", "guided_setting",
                "volume", "brightness", "mute", "unmute", "find_app", "apps", "inspect",
                "autostart", "timer", "toggle", "wifi_connect"}


class SocialRepliesTest(unittest.TestCase):
    def test_greetings_and_farewells(self):
        self.assertEqual(parse("hello").kind, "chat")
        self.assertIn("help", parse("hello").target.lower())
        self.assertIn("offline", parse("how are you").target)
        self.assertEqual(parse("bye").kind, "chat")
        self.assertEqual(parse("hi there").kind, "chat")

    def test_thanks_variants(self):
        for phrase in ("thanks", "thanks a lot", "thank you so much", "well done"):
            self.assertEqual(parse(phrase).kind, "chat", phrase)

    def test_joke_and_mood(self):
        self.assertEqual(parse("tell me a joke").kind, "chat")
        self.assertIn("joke", parse("i am bored").target)

    def test_insult_gets_calm_reply_not_refusal(self):
        text = parse("you are stupid").target
        self.assertEqual(parse("you are stupid").kind, "chat")
        self.assertNotIn("not available", text)


class CapabilityAndHonestyTest(unittest.TestCase):
    def test_identity_replies(self):
        self.assertIn("EMA", parse("who made you").target)
        self.assertIn("this computer", parse("who are you").target)
        self.assertIn("deterministic logic", parse("are you human").target)

    def test_messages_and_calls_are_platform_honest(self):
        messages = parse("can you send messages")
        self.assertEqual(messages.kind, "chat")
        self.assertIn("Android", messages.target)
        calls = parse("can you call my friend")
        self.assertEqual(calls.kind, "chat")
        self.assertIn("call", calls.target.lower())

    def test_live_information_offers_reviewed_search(self):
        for phrase in ("what is the weather today", "tell me the news", "weather in lagos"):
            intent = parse(phrase)
            self.assertEqual(intent.kind, "chat", phrase)
            self.assertIn("search web for", intent.target)

    def test_harmful_requests_are_refused_calmly(self):
        for phrase in ("can you hack a bank", "how do i hack a server"):
            intent = parse(phrase)
            self.assertEqual(intent.kind, "chat", phrase)
            self.assertTrue(intent.target.startswith("No."), phrase)

    def test_limit_questions_get_a_real_explanation(self):
        text = parse("why cant you do everything").target
        self.assertIn("offline", text)
        self.assertIn("search web", text)

    def test_technology_glossary(self):
        self.assertIn("short-range wireless", parse("what is bluetooth").target)
        self.assertIn("wireless", parse("what is wifi").target)

    def test_how_to_gets_command_guidance(self):
        text = parse("how do I open Notepad").target
        self.assertIn("open Notepad", text)
        self.assertIn("review", text)

    def test_generic_can_you_is_framed_not_refused(self):
        text = parse("can you dance for me").target
        self.assertNotIn("not available", text)
        self.assertTrue(len(text) > 30)

    def test_fallback_is_a_helpful_next_step(self):
        self.assertIn("help", FALLBACK)
        self.assertIn("search web", FALLBACK)

    def test_unknown_still_unsupported_but_with_natural_wording(self):
        intent = parse("flurble the wobble")
        self.assertEqual(intent.kind, "unsupported")
        self.assertEqual(intent.target, FALLBACK)


class ConversationSafetyTest(unittest.TestCase):
    def test_social_replies_never_become_actions(self):
        for phrase in ("hello", "thanks", "tell me a joke", "what is bluetooth",
                       "can you send messages", "what is the weather today",
                       "how do I open Notepad", "are you human", "why cant you help"):
            intent = parse(phrase)
            self.assertNotIn(intent.kind, ACTION_KINDS, phrase)

    def test_commands_still_win_over_chat(self):
        # A real command must never be swallowed by a social pattern.
        self.assertEqual(parse("open Notepad").kind, "open")
        self.assertEqual(parse("can you open Notepad").kind, "open")
        self.assertEqual(parse("search web for weather").kind, "web")

    def test_reply_is_pure_and_bounded(self):
        self.assertIsNone(reply(""))
        self.assertIsNone(reply("x" * 20000))
        self.assertIsNone(reply(None))


if __name__ == "__main__":
    unittest.main()
