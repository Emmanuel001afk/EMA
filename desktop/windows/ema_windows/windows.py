"""Windows adapters. No user text is evaluated as PowerShell or shell code."""
import base64
import ctypes
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

from .core import HELP, SETTINGS, Intent, Result, Status, app_key
from .webview_window import open_search


class Cancelled(Exception):
    pass


def _duration_label(seconds: int) -> str:
    if seconds % 3600 == 0:
        count = seconds // 3600
        return f"{count} hour{'s' if count != 1 else ''}"
    if seconds % 60 == 0:
        count = seconds // 60
        return f"{count} minute{'s' if count != 1 else ''}"
    if seconds < 60:
        return f"{seconds} second{'s' if seconds != 1 else ''}"
    return f"{seconds // 60} minutes {seconds % 60} seconds"


def run_process(args, alive=lambda: True, input_text=None, timeout=15):
    if not alive():
        raise Cancelled()
    process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    deadline = time.monotonic() + timeout
    try:
        first = True
        while True:
            try:
                output, error = process.communicate(input=input_text if first else None, timeout=.15)
                if process.returncode:
                    raise RuntimeError("Windows could not complete this operation.")
                return output
            except subprocess.TimeoutExpired:
                first = False
                if not alive():
                    raise Cancelled()
                if time.monotonic() >= deadline:
                    raise TimeoutError("The Windows operation exceeded its time budget. Check its state before retrying.")
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


def powershell(script, alive=lambda: True, input_text=None):
    # Only developer-defined static scripts reach this function. No command-string
    # interpolation; user text (like an SSID) arrives as stdin data, never as code.
    encoded = base64.b64encode(("[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); $ErrorActionPreference='Stop'; " + script).encode("utf-16-le")).decode("ascii")
    executable = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe")
    return run_process([executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], alive, input_text)


def _powershell_exe() -> str:
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe")


# --- device state scripts (static; user-supplied text never enters them) ---

_WIFI_STATUS_SCRIPT = (
    "$a = @(Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -match 'Wi-?Fi|Wireless|802\\.11|WLAN' }); "
    "if ($a.Count -eq 0) { 'no-adapter'; exit 0 }; "
    "$up = @($a | Where-Object { $_.Status -eq 'Up' }).Count -gt 0; "
    "$p = @(Get-NetConnectionProfile -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceAlias -in $a.Name }); "
    "if ($up -and $p.Count -gt 0) { 'connected:' + (($p | ForEach-Object { $_.Name }) -join '|') } "
    "elseif ($up) { 'on' } else { 'off' }"
)

_DND_PATH = "HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Notifications\\Settings"
_DND_READ = (
    "$v = (Get-ItemProperty -Path '" + _DND_PATH +
    "' -Name NOC_GLOBAL_SETTING_TOASTS_ENABLED -ErrorAction SilentlyContinue).NOC_GLOBAL_SETTING_TOASTS_ENABLED; "
    "if ($null -eq $v) { 'unset' } else { [string]$v }"
)
_DND_SET_ON = (
    "New-Item -Path '" + _DND_PATH + "' -Force | Out-Null; "
    "Set-ItemProperty -Path '" + _DND_PATH +
    "' -Name NOC_GLOBAL_SETTING_TOASTS_ENABLED -Value 0 -Type DWord; " + _DND_READ
)
_DND_SET_OFF = (
    "New-Item -Path '" + _DND_PATH + "' -Force | Out-Null; "
    "Set-ItemProperty -Path '" + _DND_PATH +
    "' -Name NOC_GLOBAL_SETTING_TOASTS_ENABLED -Value 1 -Type DWord; " + _DND_READ
)

_BATTERY_SCRIPT = (
    "$b = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1; "
    "if ($null -eq $b) { 'none' } else { \"$($b.EstimatedChargeRemaining)|$($b.BatteryStatus)\" }"
)

_WIFI_RADIO_SCRIPT = {
    True: ("$a = @(Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -match 'Wi-?Fi|Wireless|802\\.11|WLAN' }); "
           "if ($a.Count -eq 0) { throw 'No wireless adapter' }; "
           "$a | Enable-NetAdapter -Confirm:$false -ErrorAction Stop"),
    False: ("$a = @(Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -match 'Wi-?Fi|Wireless|802\\.11|WLAN' }); "
            "if ($a.Count -eq 0) { throw 'No wireless adapter' }; "
            "$a | Disable-NetAdapter -Confirm:$false -ErrorAction Stop"),
}

_WIFI_CONNECT_SCRIPT = (
    "$ssid = [Console]::In.ReadToEnd().Trim(); "
    "if ($ssid.Length -lt 1 -or $ssid.Length -gt 32) { exit 2 }; "
    "& netsh.exe wlan connect \"name=$ssid\" | Out-Null; "
    "Start-Sleep -Milliseconds 1500; "
    "$names = @(Get-NetConnectionProfile -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }); "
    "if ($names -contains $ssid) { 'connected' } else { 'failed' }"
)


def foreground():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = user.GetForegroundWindow()
    pid = ctypes.c_ulong()
    user.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    buffer = ctypes.create_unicode_buffer(1024)
    user.GetWindowTextW(ctypes.c_void_p(hwnd), buffer, len(buffer))
    return int(hwnd or 0), pid.value, buffer.value


class WindowsAssistant:
    def __init__(self, speech_status=lambda: "Speech is not initialized.", notify=None):
        if sys.platform != "win32":
            raise RuntimeError("This adapter requires Windows 10/11.")
        self.apps = []
        self.target = None
        self.speech_status = speech_status
        self._notify = notify
        self._timer_lock = threading.Lock()
        self._timers = []

    def discover(self, alive=lambda: True):
        output = powershell("@(Get-StartApps | Select-Object Name,AppID) | ConvertTo-Json -Compress", alive)
        data = json.loads(output or "[]")
        if isinstance(data, dict):
            data = [data]
        self.apps = sorted([a for a in data if a.get("Name") and a.get("AppID")], key=lambda a: a["Name"].casefold())
        return len(self.apps)

    def capture_target(self):
        hwnd, pid, title = foreground()
        if not hwnd or pid == os.getpid():
            return Result(Status.NEEDS_INPUT, "Switch to the application you want EMA to control, then select it again.")
        self.target = (hwnd, pid, title)
        return Result(Status.VERIFIED, f"Selected window: {title}. Screen commands stay scoped to this window and process.")

    def _uia(self, intent, alive):
        if not self.target:
            return Result(Status.NEEDS_INPUT, "Select a target window first using the 3-second window selector.")
        hwnd, pid, title = self.target
        # Explicitly selected window only. Never click through EMA's own command window.
        if not alive():
            raise Cancelled()
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        if foreground()[:2] != (hwnd, pid):
            return Result(Status.BLOCKED, "Windows did not foreground the selected target. Switch to it and retry; nothing was clicked or typed.")
        command = [str(Path(sys.executable).parent / "worker/EMA-worker.exe")] if getattr(sys, "frozen", False) else [sys.executable, "-m", "ema_windows", "--uia-worker"]
        request = {"hwnd": hwnd, "pid": pid, "operation": intent.kind, "target": intent.target}
        try:
            result = json.loads(run_process(command, alive, json.dumps(request), timeout=14))
            return Result(Status(result["status"]), result["message"])
        except TimeoutError:
            return Result(Status.REQUESTED, "UI observation timed out and its worker was stopped. An action may have been accepted; inspect the target before retrying.")

    # ------------------------------------------------------- device state

    def _wifi_state(self, alive) -> str:
        return powershell(_WIFI_STATUS_SCRIPT, alive).strip()

    def _toggle_device(self, target: str, want: bool, alive):
        if target == "dnd":
            return self._set_dnd(want, alive)
        if target == "wifi":
            return self._set_wifi_radio(want, alive)
        return Result(Status.UNSUPPORTED, "I don't have a direct control for that setting.")

    def _device_status(self, target: str, alive):
        if target == "wifi":
            state = self._wifi_state(alive)
            if state == "no-adapter":
                return Result(Status.VERIFIED, "I couldn't find a wireless adapter on this machine.")
            if state.startswith("connected:"):
                names = [n for n in state.split(":", 1)[1].split("|") if n]
                return Result(Status.VERIFIED, "Wi-Fi is on. Connected to " + ", ".join(names) + ".")
            if state == "on":
                return Result(Status.VERIFIED, "Wi-Fi is on, but not connected to a network.")
            return Result(Status.VERIFIED, "Wi-Fi is off.")
        if target == "dnd":
            value = powershell(_DND_READ, alive).strip()
            if value == "0":
                return Result(Status.VERIFIED, "Windows reports Do Not Disturb is on: notifications are held in the notification center.")
            return Result(Status.VERIFIED, "Windows reports Do Not Disturb is off: notifications can show normally.")
        if target == "battery":
            raw = powershell(_BATTERY_SCRIPT, alive).strip()
            if raw == "none" or not raw:
                return Result(Status.VERIFIED, "I couldn't find a battery on this machine - it looks like a desktop.")
            charge, _, status = raw.partition("|")
            note = {"1": "on battery", "2": "plugged in", "3": "plugged in, fully charged",
                    "6": "charging", "7": "charging", "8": "charging", "9": "charging"}.get(status.strip(), "")
            text = f"Battery at {charge}%"
            if note:
                text += f" ({note})"
            return Result(Status.VERIFIED, text + ".")
        return Result(Status.UNSUPPORTED, "I don't have a status read for that device.")

    def _set_dnd(self, wanted: bool, alive):
        value = powershell(_DND_SET_ON if wanted else _DND_SET_OFF, alive).strip()
        expected = "0" if wanted else "1"
        if value == expected:
            state = "on" if wanted else "off"
            return Result(Status.VERIFIED,
                          f"Do Not Disturb is {state} (read back from Windows). "
                          + ("Notifications will be held in the notification center."
                             if wanted else "Notifications can show normally."))
        return Result(Status.FAILED,
                      "Windows did not accept the Do Not Disturb change. "
                      "Open Settings > System > Notifications to set it manually.")

    def _elevate(self, script: str, alive):
        """Run a static script with administrator rights. The Windows UAC
        prompt is the user's consent; EMA never elevates silently."""
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        wrapper = ("Start-Process -FilePath '" + _powershell_exe() +
                   "' -ArgumentList '-NoLogo','-NoProfile','-EncodedCommand','" + encoded +
                   "' -Verb RunAs -Wait -WindowStyle Hidden")
        powershell(wrapper, alive)

    def _set_wifi_radio(self, wanted: bool, alive):
        state = self._wifi_state(alive)
        if state == "no-adapter":
            return Result(Status.FAILED, "I couldn't find a wireless adapter on this machine.")
        is_off = state == "off"
        if is_off == (not wanted):
            detail = ""
            if wanted and state.startswith("connected:"):
                detail = " Connected to " + state.split(":", 1)[1].replace("|", ", ") + "."
            return Result(Status.VERIFIED,
                          f"Wi-Fi is already {'on' if wanted else 'off'}." + detail)
        try:
            self._elevate(_WIFI_RADIO_SCRIPT[wanted], alive)
        except Exception:
            try:
                os.startfile("ms-settings:network-wifi")
            except Exception:
                pass
            return Result(Status.FAILED,
                          "The Wi-Fi radio change was not applied: Windows asked for "
                          "administrator approval and it was not granted. I opened the "
                          "Wi-Fi settings page instead; nothing was changed.")
        state = self._wifi_state(alive)
        now_off = state == "off"
        if now_off == (not wanted):
            detail = ""
            if wanted and state.startswith("connected:"):
                detail = " Connected to " + state.split(":", 1)[1].replace("|", ", ") + "."
            return Result(Status.VERIFIED,
                          f"Wi-Fi is {'on' if wanted else 'off'} (read back from Windows)." + detail)
        try:
            os.startfile("ms-settings:network-wifi")
        except Exception:
            pass
        return Result(Status.FAILED,
                      "Windows did not change the Wi-Fi radio state; I opened the Wi-Fi "
                      "settings page instead. Nothing else was changed.")

    def _wifi_connect(self, ssid: str, alive):
        if not re.fullmatch(r"[A-Za-z0-9 .\-_']{1,32}", ssid):
            return Result(Status.BLOCKED,
                          "Give me the network name exactly as Windows shows it "
                          "(up to 32 characters: letters, numbers, spaces, dots or dashes).")
        raw = powershell(_WIFI_CONNECT_SCRIPT, alive, input_text=ssid).strip()
        if raw == "connected":
            return Result(Status.VERIFIED, f"Connected to {ssid} (verified via Windows network profiles).")
        return Result(Status.FAILED,
                      f"Windows did not connect to {ssid}. Check the name is exact and the "
                      "network is in range; if it is a new network, connect to it once through "
                      "Windows first and it will remember it - then ask me again.")

    def _start_timer(self, intent: Intent):
        seconds = intent.value
        if not isinstance(seconds, int) or not 1 <= seconds <= 86400:
            return Result(Status.BLOCKED, "Set a timer between 1 second and 24 hours.")
        label = _duration_label(seconds)

        def fire(timer=None):
            if timer is not None:
                with self._timer_lock:
                    if timer in self._timers:
                        self._timers.remove(timer)
            if self._notify:
                self._notify(f"Timer finished: {label}.")

        timer = threading.Timer(seconds, lambda: fire(timer))
        timer.daemon = True
        with self._timer_lock:
            self._timers.append(timer)
        timer.start()
        return Result(Status.VERIFIED,
                      f"Timer set for {label}. EMA must stay open on this computer to alert you.")

    def _cancel_timers(self):
        with self._timer_lock:
            pending, self._timers = self._timers, []
        for timer in pending:
            timer.cancel()
        if pending:
            return Result(Status.VERIFIED, f"Cancelled {len(pending)} pending timer(s).")
        return Result(Status.VERIFIED, "No timers are running.")

    def _autostart(self, intent: Intent):
        from .autostart import disable, enable, status
        wanted = intent.target == "on"
        ok, message = enable() if wanted else disable()
        verified = ok and status() is wanted
        return Result(Status.VERIFIED if verified else Status.FAILED, message)

    def _volume(self, intent, alive):
        import comtypes
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        from comtypes import CLSCTX_ALL
        comtypes.CoInitialize()
        try:
            device = AudioUtilities.GetSpeakers()
            endpoint = ctypes.cast(device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), ctypes.POINTER(IAudioEndpointVolume))
            if not alive():
                raise Cancelled()
            if intent.kind == "volume":
                endpoint.SetMasterVolumeLevelScalar(intent.value / 100, None)
                verified = abs(endpoint.GetMasterVolumeLevelScalar() * 100 - intent.value) <= 1
                return Result(Status.VERIFIED if verified else Status.REQUESTED, f"Windows reports volume {round(endpoint.GetMasterVolumeLevelScalar() * 100)} percent.")
            if intent.kind in {"mute", "unmute"}:
                wanted = intent.kind == "mute"
                endpoint.SetMute(wanted, None)
                verified = bool(endpoint.GetMute()) == wanted
                return Result(Status.VERIFIED if verified else Status.REQUESTED, f"Windows reports mute {'on' if endpoint.GetMute() else 'off'}.")
            return Result(Status.VERIFIED, f"Default output volume is {round(endpoint.GetMasterVolumeLevelScalar() * 100)} percent; mute is {'on' if endpoint.GetMute() else 'off'}.")
        finally:
            comtypes.CoUninitialize()

    def execute(self, intent: Intent, alive=lambda: True):
        if not alive():
            return Result(Status.CANCELLED, "Cancelled before dispatch.")
        try:
            if intent.kind == "help":
                return Result(Status.VERIFIED, HELP)
            if intent.kind == "speech_status":
                return Result(Status.VERIFIED, self.speech_status())
            if intent.kind == "cancel":
                return Result(Status.CANCELLED, "Cancelled. Earlier actions are not undone.")
            if intent.kind == "clarify":
                return Result(Status.NEEDS_INPUT, intent.target)
            if intent.kind in {"apps", "find_app", "open"}:
                if not self.apps:
                    self.discover(alive)
                if intent.kind == "apps":
                    return Result(Status.VERIFIED, "\n".join(a["Name"] for a in self.apps) or "No Start apps were found.")
                key = app_key(intent.target)
                exact = [a for a in self.apps if app_key(a["Name"]) == key]
                matches = exact or [a for a in self.apps if key in app_key(a["Name"])]
                if intent.kind == "find_app":
                    return Result(Status.VERIFIED, "\n".join(a["Name"] for a in matches) or "No installed Start app matches.")
                if len(matches) != 1:
                    return Result(Status.NEEDS_INPUT, "Specify one installed app: " + (", ".join(a["Name"] for a in matches[:12]) or "no matches"))
                if not alive():
                    raise Cancelled()
                app = matches[0]
                os.startfile("shell:AppsFolder\\" + app["AppID"])
                return Result(Status.REQUESTED, f"Windows was asked to open {app['Name']}. This does not verify launch or an in-app task. Select its window before screen commands.")
            if intent.kind in {"settings", "guided_setting"}:
                feature = SETTINGS.get(intent.target.casefold())
                if not feature:
                    return Result(Status.UNSUPPORTED, "I don't have a verified Settings URI for that feature.")
                if not alive():
                    raise Cancelled()
                os.startfile(feature[1])
                return Result(Status.REQUESTED, f"Requested {feature[0]} settings. I have not changed its state. Some pages differ by Windows version; complete pairing, passwords and consent yourself.")
            if intent.kind in {"volume", "volume_status", "mute", "unmute"}:
                return self._volume(intent, alive)
            if intent.kind in {"brightness", "brightness_status"}:
                if intent.kind == "brightness":
                    # Value is an integer validated by the parser, not arbitrary user code.
                    if not isinstance(intent.value, int) or not 0 <= intent.value <= 100:
                        return Result(Status.BLOCKED, "Invalid brightness percentage.")
                    script = "$m=@(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods); if($m.Count -ne 1){throw 'Ambiguous or unavailable display'}; $m[0] | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=[uint32]0;Brightness=[byte]" + str(intent.value) + "} | Out-Null; "
                else:
                    script = ""
                values = json.loads(powershell(script + "@(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -ExpandProperty CurrentBrightness) | ConvertTo-Json -Compress", alive))
                if not isinstance(values, list):
                    values = [values]
                verified = intent.kind == "brightness_status" or (len(values) == 1 and abs(int(values[0]) - intent.value) <= 1)
                return Result(Status.VERIFIED if verified else Status.REQUESTED, f"Windows reports display brightness: {values} percent. External monitors may not expose this control.")
            if intent.kind in {"inspect", "click", "type", "scroll"}:
                return self._uia(intent, alive)
            if intent.kind == "knowledge":
                # Read-only offline answer: never authorises a device action.
                return Result(Status.VERIFIED, intent.target)
            if intent.kind == "chat":
                # Conversational reply: read-only, no device effect.
                return Result(Status.VERIFIED, intent.target)
            if intent.kind == "device_status":
                return self._device_status(intent.target, alive)
            if intent.kind == "toggle":
                return self._toggle_device(intent.target, bool(intent.value), alive)
            if intent.kind == "wifi_connect":
                return self._wifi_connect(intent.target, alive)
            if intent.kind == "timer":
                return self._start_timer(intent)
            if intent.kind == "cancel_timer":
                return self._cancel_timers()
            if intent.kind == "autostart":
                return self._autostart(intent)
            if intent.kind == "web":
                if not alive():
                    raise Cancelled()
                opened, message = open_search(intent.target)
                return Result(Status.REQUESTED if opened else Status.FAILED, message)
            return Result(Status.UNSUPPORTED, intent.target or "This action is not implemented on Windows.")
        except Cancelled:
            return Result(Status.CANCELLED, "Cancelled. An already-dispatched action cannot be undone; check the target.")
        except Exception as exc:
            status = Status.REQUESTED if intent.kind in {"open", "guided_setting", "settings", "click", "type", "scroll", "volume", "brightness", "mute", "unmute", "web"} else Status.FAILED
            return Result(status, f"Windows could not verify this operation ({type(exc).__name__}). It will not be repeated automatically. Check the device state before retrying.")
