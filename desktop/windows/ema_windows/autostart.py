"""Per-user Windows autostart for the packaged EMA app.

Uses the HKCU Run key: visible in Task Manager's Startup apps, per-user, no
administrator rights, and every write is read back before EMA claims success.
Source checkouts are not autostarted - only the packaged EMA.exe is.
"""
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "EMA"


def _command() -> str | None:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return None


def status() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
        return True
    except OSError:
        return False


def enable() -> tuple:
    if sys.platform != "win32":
        return False, "Start with Windows requires Windows 10/11."
    command = _command()
    if command is None:
        return False, "Start with Windows applies to the packaged EMA.exe; build it with build.ps1 first."
    import winreg
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
    except OSError as exc:
        return False, f"Could not write the startup entry ({type(exc).__name__}). EMA is not set to start with Windows."
    if status():
        return True, "Verified: EMA will start when you sign in to Windows. This entry points at the current folder; keep it in place."
    return False, "The startup entry was written but could not be read back. EMA is not claiming it is enabled."


def disable() -> tuple:
    if sys.platform != "win32":
        return False, "Start with Windows requires Windows 10/11."
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        return True, "Verified: EMA is not set to start with Windows."
    except OSError as exc:
        return False, f"Could not remove the startup entry ({type(exc).__name__}). Check Task Manager's Startup apps."
    if not status():
        return True, "Verified: EMA is no longer set to start with Windows."
    return False, "The startup entry still exists after removal. EMA is not claiming it is disabled."
