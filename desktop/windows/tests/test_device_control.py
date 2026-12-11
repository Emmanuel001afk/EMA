"""Direct device control: parse coverage plus execute paths with the
PowerShell layer mocked so the logic runs on any OS. Every state change is
read back; nothing claims success Windows did not confirm."""
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ema_windows.windows as win  # noqa: E402
from ema_windows.core import Intent, Status, parse  # noqa: E402
from ema_windows.windows import WindowsAssistant  # noqa: E402


def bare():
    backend = WindowsAssistant.__new__(WindowsAssistant)
    backend.apps = []
    backend.target = None
    backend.speech_status = lambda: "ok"
    backend._notify = None
    backend._timer_lock = threading.Lock()
    backend._timers = []
    return backend


class DeviceParseTest(unittest.TestCase):
    def test_status_questions(self):
        self.assertEqual(parse("is wifi on").kind, "device_status")
        self.assertEqual(parse("is wifi on").target, "wifi")
        self.assertEqual(parse("dnd status").target, "dnd")
        self.assertEqual(parse("battery status").target, "battery")
        self.assertEqual(parse("what's my battery").target, "battery")

    def test_toggle_directions(self):
        cases = {"turn on wifi": 1, "turn off wifi": 0, "wifi on": 1, "wifi off": 0,
                 "do not disturb on": 1, "do not disturb off": 0, "turn on dnd": 1,
                 "enable wifi": 1, "disable wifi": 0, "put on dnd": 1}
        for phrase, want in cases.items():
            intent = parse(phrase)
            self.assertEqual("toggle", intent.kind, phrase)
            self.assertEqual(want, intent.value, phrase)

    def test_connect_forms(self):
        self.assertEqual(parse("connect to network Lagos Office").kind, "wifi_connect")
        self.assertEqual(parse("connect to network Lagos Office").target, "lagos office")
        self.assertEqual(parse("connect to lagos office wifi").target, "lagos office")
        # Possessive phrasing asks for the exact name instead of guessing.
        intent = parse("connect to Mummy's wifi")
        self.assertEqual(intent.kind, "clarify")
        self.assertIn("exact network name", intent.target)

    def test_questions_stay_read_only(self):
        for phrase in ("is wifi on", "dnd status", "battery status"):
            self.assertNotIn(parse(phrase).kind, ("toggle", "wifi_connect"))


class DeviceExecuteTest(unittest.TestCase):
    def setUp(self):
        self._original = win.powershell
        self.calls = []

    def tearDown(self):
        win.powershell = self._original

    def mock(self, handler):
        def fake(script, alive=lambda: True, input_text=None):
            self.calls.append((script, input_text))
            return handler(script, input_text)
        win.powershell = fake

    def test_wifi_status_connected(self):
        self.mock(lambda script, input_text: "connected:Lagos")
        result = bare().execute(Intent("device_status", "wifi"))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertEqual(result.message, "Wi-Fi is on. Connected to Lagos.")

    def test_wifi_status_off_and_no_adapter(self):
        self.mock(lambda script, input_text: "off")
        self.assertEqual(bare().execute(Intent("device_status", "wifi")).message, "Wi-Fi is off.")
        self.mock(lambda script, input_text: "no-adapter")
        self.assertIn("wireless adapter", bare().execute(Intent("device_status", "wifi")).message)

    def test_dnd_status_read_back(self):
        self.mock(lambda script, input_text: "0")
        result = bare().execute(Intent("device_status", "dnd"))
        self.assertIn("is on", result.message)
        self.mock(lambda script, input_text: "1")
        self.assertIn("is off", bare().execute(Intent("device_status", "dnd")).message)

    def test_battery_status(self):
        self.mock(lambda script, input_text: "76|2")
        result = bare().execute(Intent("device_status", "battery"))
        self.assertEqual(result.message, "Battery at 76% (plugged in).")
        self.mock(lambda script, input_text: "none")
        self.assertIn("desktop", bare().execute(Intent("device_status", "battery")).message)

    def test_dnd_toggle_verified_and_failed(self):
        self.mock(lambda script, input_text: "0")
        result = bare().execute(Intent("toggle", "dnd", value=1))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertIn("is on", result.message)
        # Write echoed a value that does not match the request: report failure.
        self.mock(lambda script, input_text: "1")
        result = bare().execute(Intent("toggle", "dnd", value=1))
        self.assertEqual(result.status, Status.FAILED)

    def test_wifi_toggle_reads_state_changes_and_reads_back(self):
        # First status read: off; after elevation: on.
        states = ["off", "on"]

        def handler(script, input_text):
            if script is win._WIFI_STATUS_SCRIPT:
                return states.pop(0)
            if script.startswith("Start-Process"):
                return ""
            raise AssertionError("unexpected script")

        self.mock(handler)
        result = bare().execute(Intent("toggle", "wifi", value=1))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertIn("Wi-Fi is on", result.message)

    def test_wifi_toggle_reports_declined_elevation_honestly(self):
        # Radio starts on; the user declines the UAC prompt for turning it off.
        states = ["on", "on"]

        def handler(script, input_text):
            if script is win._WIFI_STATUS_SCRIPT:
                return states.pop(0)
            if script.startswith("Start-Process"):
                raise RuntimeError("cancelled by user")
            raise AssertionError("unexpected script")

        self.mock(handler)
        result = bare().execute(Intent("toggle", "wifi", value=0))
        self.assertEqual(result.status, Status.FAILED)
        self.assertIn("administrator approval", result.message)
        self.assertIn("nothing was changed", result.message)

    def test_wifi_connect_verified_and_honest_failure(self):
        self.mock(lambda script, input_text: "connected")
        result = bare().execute(Intent("wifi_connect", "lagos office"))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertIn("lagos office", result.message)
        # SSID travelled as stdin data, never inside the script.
        self.assertEqual(self.calls[-1][1], "lagos office")

        self.mock(lambda script, input_text: "failed")
        result = bare().execute(Intent("wifi_connect", "lagos office"))
        self.assertEqual(result.status, Status.FAILED)
        self.assertIn("did not connect", result.message)

    def test_wifi_connect_blocks_overlong_names_without_running_anything(self):
        result = bare().execute(Intent("wifi_connect", "x" * 40))
        self.assertEqual(result.status, Status.BLOCKED)
        self.assertEqual(self.calls, [])

    def test_chat_execute_is_read_only(self):
        self.mock(lambda script, input_text: self.fail("must not run PowerShell"))
        result = bare().execute(Intent("chat", "Hello. What can I help you with?"))
        self.assertEqual(result.status, Status.VERIFIED)
        self.assertEqual(result.message, "Hello. What can I help you with?")


if __name__ == "__main__":
    unittest.main()
