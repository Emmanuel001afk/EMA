"""Native webview window for explicit web searches.

The Tk shell never hosts a webview: webview.start() owns the main thread, so
the window runs as a dedicated child process of EMA.exe - the same
spawn-a-worker pattern the UI Automation worker uses. The renderer is forced
to EdgeChromium, i.e. Microsoft Edge WebView2: the Windows platform web
container, the desktop counterpart of Android WebView. There is no silent
renderer fallback. If the WebView2 Runtime is missing or the child cannot
start, the search falls back to the user's default browser and says so.
"""
import subprocess
import sys
import webbrowser
from urllib.parse import quote_plus

SEARCH_ORIGIN = "https://www.google.com/search?q="
BROWSER_MESSAGE = (
    "Web search was requested in your browser; internet is required. "
    "Results have not been inspected."
)
WEBVIEW_MESSAGE = (
    "Web search opened in EMA's webview window (Edge WebView2); internet is "
    "required. Results have not been inspected."
)


def search_url(query: str) -> str:
    return SEARCH_ORIGIN + quote_plus(query)


def argv_for(url: str) -> list:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--webview-url", url]
    return [sys.executable, "-m", "ema_windows", "--webview-url", url]


def webview2_runtime_present() -> bool:
    """True when the Evergreen WebView2 Runtime is registered.

    Checks the documented EdgeUpdate Clients `pv` values (machine and user
    hives). Off Windows there is never a WebView2 Runtime.
    """
    if sys.platform != "win32":
        return False
    import winreg
    clients = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    wow = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for hive, path in (
        (winreg.HKEY_LOCAL_MACHINE, wow),
        (winreg.HKEY_LOCAL_MACHINE, clients),
        (winreg.HKEY_CURRENT_USER, clients),
    ):
        try:
            with winreg.OpenKey(hive, path) as key:
                value, _ = winreg.QueryValueEx(key, "pv")
        except OSError:
            continue
        if value and value != "0.0.0.0":
            return True
    return False


def spawn(url: str) -> bool:
    """Start the child webview process. True only when it was launched."""
    if not url.startswith(("https://", "http://")):
        return False
    try:
        subprocess.Popen(
            argv_for(url),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except OSError:
        return False
    return True


def open_search(query: str) -> tuple:
    """Explicit web search: native webview window first, default browser as
    the honest fallback. Returns (ok, message) for the transcript."""
    url = search_url(query)
    if webview2_runtime_present() and spawn(url):
        return True, WEBVIEW_MESSAGE
    try:
        opened = webbrowser.open(url)
    except Exception:
        opened = False
    return bool(opened), BROWSER_MESSAGE


def self_test() -> int:
    """Packaged smoke test: runtime registered, pywebview importable, and a
    real WebView2 window opens (auto-closed after six seconds)."""
    if not webview2_runtime_present():
        print("FAIL: WebView2 Runtime is not registered on this machine", flush=True)
        return 1
    try:
        import webview
        import webview.platforms.winforms  # noqa: F401 - proves pythonnet/WinForms packaging
        import webview.platforms.edgechromium  # noqa: F401 - proves WebView2 assemblies are packaged
    except Exception as exc:
        print(f"FAIL: pywebview packaging is incomplete ({type(exc).__name__}: {exc})", flush=True)
        return 1
    import os
    import threading
    import time
    webview.create_window("EMA webview self-test", "about:blank", width=640, height=400)

    def auto_close():
        time.sleep(6)
        os._exit(0)

    threading.Thread(target=auto_close, daemon=True).start()
    try:
        webview.start(gui="edgechromium")
    except Exception as exc:
        print(f"FAIL: WebView2 window did not start ({type(exc).__name__}: {exc})", flush=True)
        return 1
    return 0


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--webview-self-test" in args:
        return self_test()
    if "--webview-url" not in args:
        print("usage: --webview-url <url> | --webview-self-test", flush=True)
        return 2
    index = args.index("--webview-url")
    url = args[index + 1] if index + 1 < len(args) else ""
    if not url.startswith(("https://", "http://")):
        print("FAIL: refusing to open a non-http(s) URL", flush=True)
        return 2
    if not webview2_runtime_present():
        print("FAIL: WebView2 Runtime is not registered", flush=True)
        return 3
    try:
        import webview
    except Exception as exc:
        print(f"FAIL: pywebview is unavailable ({type(exc).__name__}: {exc})", flush=True)
        return 4
    webview.create_window("EMA - web search", url, width=1100, height=800)
    try:
        webview.start(gui="edgechromium")
    except Exception as exc:
        print(f"FAIL: WebView2 window did not start ({type(exc).__name__}: {exc})", flush=True)
        return 5
    return 0
