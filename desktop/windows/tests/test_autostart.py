"""Startup/autostart service: portable contract tests plus a Windows-only
registry roundtrip. Every claim is read back from the Run key."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ema_windows import autostart  # noqa: E402
from ema_windows.core import parse  # noqa: E402


class AutostartParseTest(unittest.TestCase):
    def test_on_and_off(self):
        self.assertEqual(parse("start with Windows on").kind, "autostart")
        self.assertEqual(parse("start with Windows on").target, "on")
        self.assertEqual(parse("start with windows off").target, "off")
        self.assertEqual(parse("autostart on").kind, "autostart")

    def test_question_phrases_are_not_autostart(self):
        # "start with windows" without on/off must not silently enable anything.
        self.assertNotEqual(parse("start with Windows").kind, "autostart")


class AutostartPortableTest(unittest.TestCase):
    def test_source_checkout_never_claims_a_startup_command(self):
        if getattr(sys, "frozen", False):
            self.skipTest("running frozen")
        self.assertIsNone(autostart._command())

    @unittest.skipIf(sys.platform == "win32", "non-Windows behaviour covered on CI's Linux job")
    def test_non_windows_is_honest(self):
        self.assertFalse(autostart.status())
        ok, message = autostart.enable()
        self.assertFalse(ok)
        self.assertIn("Windows", message)
        ok, message = autostart.disable()
        self.assertFalse(ok)
        self.assertIn("Windows", message)

    def test_key_constants_are_per_user(self):
        self.assertEqual(autostart.RUN_KEY, r"Software\Microsoft\Windows\CurrentVersion\Run")
        self.assertEqual(autostart.VALUE_NAME, "EMA")


@unittest.skipUnless(sys.platform == "win32", "requires a real Windows registry")
class AutostartWindowsRoundtripTest(unittest.TestCase):
    def test_disable_is_safe_when_absent(self):
        autostart.disable()
        self.assertFalse(autostart.status())
        ok, message = autostart.disable()
        self.assertTrue(ok)
        self.assertIn("Verified", message)


class TimerParseTest(unittest.TestCase):
    def test_timer_units(self):
        self.assertEqual(parse("set timer for 10 minutes").kind, "timer")
        self.assertEqual(parse("set timer for 10 minutes").value, 600)
        self.assertEqual(parse("set a timer for 30 seconds").value, 30)
        self.assertEqual(parse("timer for 2 hours").value, 7200)
        self.assertEqual(parse("start timer for 45 seconds").value, 45)

    def test_timer_cap_clarifies(self):
        intent = parse("set timer for 100 hours")
        self.assertEqual(intent.kind, "clarify")
        self.assertIn("24 hours", intent.target)

    def test_cancel_timer(self):
        self.assertEqual(parse("cancel timer").kind, "cancel_timer")
        self.assertEqual(parse("stop timers").kind, "cancel_timer")

    def test_cancel_timer_is_not_the_global_cancel(self):
        # 'cancel timer' must not fall into the generic stop-everything intent.
        self.assertNotEqual(parse("cancel timer").kind, "cancel")


class TimerExecutionPortableTest(unittest.TestCase):
    """WindowsAssistant is win32-guarded, so build a bare instance for the
    pure-Python timer/knowledge paths."""

    @staticmethod
    def bare(notify=None):
        from ema_windows.windows import WindowsAssistant
        backend = WindowsAssistant.__new__(WindowsAssistant)
        backend._notify = notify
        import threading
        backend._timer_lock = threading.Lock()
        backend._timers = []
        return backend

    def test_knowledge_execute_is_read_only(self):
        from ema_windows.core import Intent, Status
        backend = self.bare()
        result = backend.execute(Intent("knowledge", "The capital of Ghana is Accra."))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertEqual(result.message, "The capital of Ghana is Accra.")

    def test_timer_fires_notification(self):
        import time
        from ema_windows.core import Intent, Status
        messages = []
        backend = self.bare(notify=messages.append)
        result = backend.execute(Intent("timer", value=1))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertIn("1 second", result.message)
        for _ in range(40):
            if messages:
                break
            time.sleep(0.05)
        self.assertEqual(messages, ["Timer finished: 1 second."])

    def test_cancel_timer(self):
        from ema_windows.core import Intent, Status
        backend = self.bare()
        backend.execute(Intent("timer", value=60))
        result = backend.execute(Intent("cancel_timer"))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertIn("Cancelled 1", result.message)
        self.assertEqual(backend._timers, [])
        self.assertIn("No timers", backend.execute(Intent("cancel_timer")).message)


if __name__ == "__main__":
    unittest.main()
