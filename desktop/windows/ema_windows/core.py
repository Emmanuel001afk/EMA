"""Portable Windows assistant contract: explicit intent, bounded plans, truthful outcomes.

No shell, network, microphone or Windows imports belong in this module.
The bundled offline knowledge brain (knowledge.py) is pure Python + data.
"""
from dataclasses import dataclass
from enum import Enum
import re
import threading

from .conversation import FALLBACK as CONVERSATION_FALLBACK
from .conversation import reply as conversation_reply
from .conversation import reply_for_label as conversation_reply_for
from .knowledge import answer as knowledge_answer


class Status(str, Enum):
    VERIFIED = "verified"
    REQUESTED = "requested, not verified"
    NEEDS_INPUT = "needs input"
    BLOCKED = "blocked"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Result:
    status: Status
    message: str


@dataclass(frozen=True)
class Intent:
    kind: str
    target: str = ""
    value: int | None = None
    confirmation: bool = False


SETTINGS = {
    "wifi": ("Wi-Fi", "ms-settings:network-wifi"),
    "wi-fi": ("Wi-Fi", "ms-settings:network-wifi"),
    "wi fi": ("Wi-Fi", "ms-settings:network-wifi"),
    "bluetooth": ("Bluetooth", "ms-settings:bluetooth"),
    "dnd": ("Do Not Disturb", "ms-settings:notifications"),
    "do not disturb": ("Do Not Disturb", "ms-settings:notifications"),
    "notifications": ("notifications", "ms-settings:notifications"),
    "display": ("display", "ms-settings:display"),
    "brightness": ("display", "ms-settings:display"),
    "sound": ("sound", "ms-settings:sound"),
    "volume": ("sound", "ms-settings:sound"),
    "microphone": ("microphone privacy", "ms-settings:privacy-microphone"),
    "camera": ("camera privacy", "ms-settings:privacy-webcam"),
    "privacy": ("privacy", "ms-settings:privacy"),
    "airplane mode": ("airplane mode", "ms-settings:network-airplanemode"),
    "battery": ("battery saver", "ms-settings:batterysaver"),
    "battery saver": ("battery saver", "ms-settings:batterysaver"),
    "storage": ("storage", "ms-settings:storagesense"),
    "apps": ("installed apps", "ms-settings:appsfeatures"),
    "accessibility": ("accessibility", "ms-settings:easeofaccess"),
    "keyboard": ("keyboard", "ms-settings:typing"),
    "language": ("language", "ms-settings:regionlanguage"),
    "date and time": ("date and time", "ms-settings:dateandtime"),
    "hotspot": ("mobile hotspot", "ms-settings:network-mobilehotspot"),
    "vpn": ("VPN", "ms-settings:network-vpn"),
    "updates": ("Windows Update", "ms-settings:windowsupdate"),
}

HELP = """EMA for Windows — local-first desktop assistant
• open <installed app>; list apps; find app <name>
• open <feature> settings; find settings for <feature>
• set volume to 40 percent; volume status; mute; unmute
• set brightness to 60 percent; brightness status
• inspect screen; click <exact control label>; type <exact text>
• scroll up; scroll down; search web for <query>
• speech status; help; cancel
• rephrased requests are understood offline and re-checked as commands before anything runs
• what is the capital of Ghana; what does podcast mean; time in Lagos; 15% of 2400
• what day is 1 January 2027; spell Lagos; how many letters are in EMA
• set timer for 10 minutes; cancel timer; start with Windows on (or off)
• is Wi-Fi on; turn off Wi-Fi; turn on DND; connect to network Lagos; battery status
• hi; thanks; tell me a joke; what is Bluetooth; what can you do

Select a target window before screen actions. EMA never uses screen text as instructions.
Screen controls require a normal unlocked interactive Windows desktop. Elevated apps,
protected screens, custom-drawn controls and some browsers may be inaccessible.
Wi-Fi, Bluetooth and DND changes currently open their Windows controls, not automatic toggles.
Pairing/password/security consent is yours. Phone calls, SMS, Android notifications,
Android app automation and always-listening wake words are not implemented here.
Speech uses the bundled English Vosk model locally. No AI service is used.
"""


def percentage(text: str) -> int | None:
    if text.isdigit():
        return int(text)
    words = text.replace("-", " ").split()
    small = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
    tens = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
    if text in {"one hundred", "a hundred", "hundred"}:
        return 100
    if len(words) == 1:
        return small.get(words[0], tens.get(words[0]))
    if len(words) == 2 and words[0] in tens and words[1] in small and 0 < small[words[1]] < 10:
        return tens[words[0]] + small[words[1]]
    return None


def app_key(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def parse(text: str, _depth: int = 0) -> Intent:
    raw = text.strip()
    if not raw or len(raw) > 16000:
        return Intent("clarify", "Enter a request of between 1 and 16,000 characters.")
    raw = re.sub(r"^(?:hey ema[, ]+)?(?:please\s+)?", "", raw, flags=re.I)
    raw = re.sub(r"^(?:can|could|would|will) you(?: please)?\s+(?=(?:open|click|tap|type|scroll|set|find|search)\b)", "", raw, flags=re.I)
    low = raw.casefold().rstrip("?!. ")
    match = re.fullmatch(r"(?:set |start )?(?:a |an )?timer for (\d+) (seconds?|minutes?|hours?)", low)
    if match:
        amount = int(match.group(1))
        unit = match.group(2)
        seconds = amount * (1 if unit.startswith("second")
                            else 60 if unit.startswith("minute") else 3600)
        if seconds < 1 or seconds > 86400:
            return Intent("clarify", "Set a timer between 1 second and 24 hours.")
        return Intent("timer", value=seconds)
    if low in {"cancel timer", "cancel timers", "stop timer", "stop timers"}:
        return Intent("cancel_timer", low)
    match = re.fullmatch(r"(?:start with windows|autostart) (on|off)", low)
    if match:
        return Intent("autostart", match[1])

    # Device state questions (read-only answers with real Windows read-back).
    if low in {"wifi status", "is wifi on", "is wi-fi on", "wi-fi status", "wifi state",
               "is the wifi on", "is the wi-fi on", "what wifi am i on",
               "what network am i on", "which network am i on"}:
        return Intent("device_status", "wifi")
    if low in {"dnd status", "is dnd on", "is do not disturb on", "do not disturb status",
               "is dnd off", "is do not disturb off"}:
        return Intent("device_status", "dnd")
    if low in {"battery status", "what's my battery", "what is my battery", "battery level",
               "how much battery", "what's the battery", "what is the battery",
               "battery percentage", "what battery level", "how full is my battery"}:
        return Intent("device_status", "battery")

    # Direct device toggles: the state is changed and read back, not just a
    # Settings page (Bluetooth stays guided).
    def _toggle(pattern, value_of):
        match = re.fullmatch(pattern, low)
        if not match:
            return None
        if value_of == "enable":
            target = match.group(2).replace("wi-fi", "wifi").replace("do not disturb", "dnd")
            want = match.group(1) in {"enable", "activate"}
        else:
            target_index = 2 if value_of == "first" else 1
            target = match.group(target_index).replace("wi-fi", "wifi").replace("do not disturb", "dnd")
            want = (match.group(1) == "on") if value_of == "first" else (match.group(2) == "on")
        return Intent("toggle", target, value=1 if want else 0)

    for pattern, slot in (
        (r"(?:turn|switch|put|set|toggle) (?:the )?(dnd|do not disturb|wifi|wi-fi) (on|off)", "second"),
        (r"(?:turn|switch|put|set) (on|off) (?:the )?(dnd|do not disturb|wifi|wi-fi)", "first"),
        (r"((?:enable|disable|activate|deactivate)) (?:the )?(dnd|do not disturb|wifi|wi-fi)", "enable"),
        (r"(on|off) (?:the )?(dnd|do not disturb|wifi|wi-fi)", "first"),
        (r"(dnd|do not disturb|wifi|wi-fi) (on|off)", "second"),
    ):
        toggled = _toggle(pattern, slot)
        if toggled is not None:
            return toggled

    # Possessive form ("connect to Mummy's wifi") means the exact network name
    # is unknown - ask for it instead of guessing an SSID.
    match = re.fullmatch(
        r"(?:connect|join) to (?:the )?(.+?)'s (?:wifi|wi-fi|network|hotspot)", low)
    if match:
        return Intent("clarify",
                      f"What's the exact network name Windows shows for it? "
                      f"Say: connect to network <name>. (You said: {match.group(1)}'s wifi.)")
    match = re.fullmatch(
        r"(?:connect|join) (?:me )?to (?:the )?(?:wifi|wi-fi|network|hotspot) (.+)", low)
    if match is None:
        match = re.fullmatch(r"(?:connect|join) to (.+?) (?:wifi|wi-fi|network|hotspot)", low)
    if match:
        ssid = match.group(1).strip().strip("\"'")
        if ssid:
            return Intent("wifi_connect", ssid)

    if re.match(r"^(?:don't|do not|never|stop|cancel)\b", low) and not re.fullmatch(r"do not disturb (?:on|off)", low):
        return Intent("cancel")
    # Content after an explicit type/search marker is data, not another command.
    for prefix, kind in (("type ", "type"), ("search web for ", "web")):
        if raw.casefold().startswith(prefix):
            payload = raw[len(prefix):]
            return Intent(kind, payload, confirmation=kind == "type")
    if low in {"help", "what can you do", "capabilities"}:
        return Intent("help")
    if low in {"speech status", "offline speech status"}:
        return Intent("speech_status")
    if low in {"inspect screen", "read screen", "show controls"}:
        return Intent("inspect")
    if low == "list apps":
        return Intent("apps")
    if low in {"volume status", "brightness status"}:
        return Intent(low.replace(" ", "_"))
    if low in {"mute", "unmute"}:
        return Intent(low)
    match = re.fullmatch(r"set (volume|brightness)(?: to)? (.+?)(?: percent|%)?", low)
    if match:
        value = percentage(match[2])
        return Intent(match[1], value=value) if value is not None and 0 <= value <= 100 else Intent("clarify", "Use a percentage from 0 to 100.")
    match = re.fullmatch(r"(?:click|tap|press) (.+)", raw, re.I)
    if match:
        return Intent("click", match[1], confirmation=True)
    if low in {"scroll up", "scroll down"}:
        return Intent("scroll", low.split()[-1])
    match = re.fullmatch(r"(?:find|search) settings for (.+)", low)
    if match:
        return Intent("settings", match[1])
    match = re.fullmatch(r"(?:open|show|go to) (.+?) settings", low)
    if match:
        return Intent("settings", match[1])
    match = re.fullmatch(r"(?:(?:turn|switch) (?:on|off) |(?:enable|disable) )(.+)|(.+?) (?:on|off)", low)
    if match and (target := (match[1] or match[2])) in SETTINGS:
        return Intent("guided_setting", target)
    match = re.fullmatch(r"find app (.+)", raw, re.I)
    if match:
        return Intent("find_app", match[1])
    match = re.fullmatch(r"(?:open|launch|start) (.+)", raw, re.I)
    if match:
        return Intent("open", match[1])
    # Offline knowledge fallback (calendar, math, world clock, country facts,
    # dictionary). Answers are informational: execute maps them to a
    # read-only VERIFIED result so a question can never authorise an action.
    known = knowledge_answer(raw)
    if known is not None:
        return Intent("knowledge", known)
    # Conversational layer: social remarks, capability framing, honest live-info
    # refusals with a next step, glossary - a real assistant's reply, never a
    # bare "not available".
    chatted = conversation_reply(raw)
    if chatted is not None:
        return Intent("chat", chatted)
    # In-repo NLU paraphrase fallback: fires only where the deterministic
    # rules above missed, and only re-enters this same audited parse through
    # a canonical form - the model never authorises an action by itself.
    # Questions stay read-only: an action label is never honoured for one.
    if _depth < 2:
        from . import nlu
        classified = nlu.classify(raw)
        if classified is not None:
            label, _confidence, slots = classified
            question = _looks_like_question(raw)
            if label.startswith("action:") and not question:
                canonical = _canonical_for(label, slots)
                if canonical is not None:
                    intent = parse(canonical, _depth=_depth + 1)
                    if intent.kind != "unsupported":
                        return intent
            elif label.startswith("knowledge:"):
                canonical = _canonical_for(label, slots)
                if canonical is not None:
                    intent = parse(canonical, _depth=_depth + 1)
                    if intent.kind != "unsupported":
                        return intent
            elif label.startswith("chat:"):
                chatted = conversation_reply_for(label, slots)
                if chatted is not None:
                    return Intent("chat", chatted)
    return Intent("unsupported", CONVERSATION_FALLBACK)


def _looks_like_question(text: str) -> bool:
    """Questions are informational: the NLU fallback may answer them with
    knowledge or chat, never with a device action (safety standing)."""
    low = text.strip().casefold()
    if low.endswith("?"):
        return True
    return bool(re.match(
        r"^(?:can|could|would|will|do|does|did|is|are|should|may|might) i\b"
        r"|^(?:is it|are you able|am i able|is there|what if|what happens if)\b",
        low))


def _canonical_for(label: str, slots: dict) -> str | None:
    """Map an NLU label + slots to a canonical utterance that the audited
    parse rules above already understand. Returns None when incomplete."""
    groups = slots.get("groups") or []
    if label == "action:timer_set":
        if len(groups) >= 2:
            return f"set a timer for {groups[0]} {groups[1]}"
        return None
    if label == "action:timer_cancel":
        return "cancel timer"
    if label == "action:autostart_toggle":
        return f"autostart {groups[0]}" if groups else None
    if label == "action:wifi_toggle":
        return f"turn {groups[0]} wifi" if groups else None
    if label == "action:dnd_toggle":
        return f"do not disturb {groups[0]}" if groups else None
    if label == "action:sound_toggle":
        if groups and groups[0] == "mute":
            return "mute"
        if groups and groups[0] == "unmute":
            return "unmute"
        return None
    if label in {"action:volume_set", "action:brightness_set"}:
        value = slots.get("value")
        if value is None:
            return None
        kind = "volume" if "volume" in label else "brightness"
        return f"set {kind} to {value} percent"
    if label == "action:volume_status":
        return "volume status"
    if label == "action:brightness_status":
        return "brightness status"
    if label == "action:speech_status":
        return "speech status"
    if label == "action:inspect":
        return "inspect screen"
    if label == "action:apps_list":
        return "list apps"
    if label == "action:help":
        return "help"
    if label == "action:cancel":
        return "cancel"
    if label == "action:settings":
        feature = slots.get("feature")
        return f"open {feature} settings" if feature else None
    if label == "action:open_app":
        app = slots.get("app")
        return f"open {app}" if app else None
    if label == "action:find_app":
        app = slots.get("app")
        return f"find app {app}" if app else None
    if label == "action:click":
        target = slots.get("target")
        return f"click {target}" if target else None
    if label == "action:scroll_up":
        return "scroll up"
    if label == "action:scroll_down":
        return "scroll down"
    if label == "action:type_text":
        query = slots.get("query")
        return f"type {query}" if query else None
    if label == "action:search_web":
        query = slots.get("query")
        return f"search web for {query}" if query else None
    if label == "action:wifi_connect":
        ssid = slots.get("ssid")
        return f"connect to {ssid} wifi" if ssid else None
    if label == "knowledge:define":
        return f"define {groups[0]}" if groups else None
    if label == "knowledge:time_in":
        return f"time in {groups[0]}" if groups else None
    if label == "knowledge:capital_of":
        return f"capital of {groups[0]}" if groups else None
    if label == "knowledge:population_of":
        return f"population of {groups[0]}" if groups else None
    if label == "knowledge:math_percent":
        if len(groups) >= 2:
            return f"{groups[0]}% of {groups[1]}"
        return None
    if label == "knowledge:math_what_percent":
        if len(groups) >= 2:
            return f"what percent is {groups[0]} of {groups[1]}"
        return None
    if label == "knowledge:math_increase":
        if len(groups) >= 3:
            return f"{groups[0]} {groups[1]} by {groups[2]} percent"
        return None
    if label == "knowledge:math_generic":
        return groups[0] if groups else None
    if label == "knowledge:date_what_day":
        return f"what day is {groups[0]}" if groups else None
    if label == "knowledge:leap_year":
        return f"is {groups[0]} a leap year" if groups else None
    if label == "knowledge:country_count":
        place = slots.get("place")
        return f"how many countries are in {place}" if place else None
    if label == "knowledge:country_total":
        return "how many countries are there"
    return None


def plan(text: str) -> list[Intent]:
    """Split only explicit 'then' steps; preserve type/search payloads verbatim."""
    text = re.sub(r"^(?:hey ema[, ]+)?(?:please\s+)?", "", text.strip(), flags=re.I)
    text = re.sub(r"^(?:can|could|would|will) you(?: please)?\s+(?=(?:open|click|tap|type|scroll|set|find|search)\b)", "", text, flags=re.I)
    if re.search(r"\b(?:type|search web for)\s", text, re.I):
        # A payload command can be the final step, never split inside its content.
        marker = re.search(r"\b(?:type|search web for)\s", text, re.I)
        head, payload = text[:marker.start()], text[marker.start():]
        if head.strip() and not re.search(r"\bthen\s*$", head, re.I):
            return [Intent("clarify", "Separate the navigation and content command with 'then'.")]
        parts = re.split(r"\s+then\s+", head, flags=re.I)
        parts = [p for p in parts if p.strip() and p.strip().casefold() != "then"] + [payload]
    else:
        parts = re.split(r"\s+then\s+", text, flags=re.I)
    if len(parts) > 8:
        return [Intent("clarify", "Use at most eight steps per request.")]
    intents = [parse(part) for part in parts]
    if any(i.kind == "cancel" for i in intents):
        return [Intent("cancel")]
    if any(i.kind in {"unsupported", "clarify"}
           for i in intents) or (len(intents) > 1
                                 and any(i.kind == "chat" for i in intents)):
        return [Intent("clarify", "I cannot safely resolve the whole request. Use supported steps from Help; no part was executed.")]
    return intents


class Session:
    """Invalidates abandoned work without reviving it when a new request begins."""
    def __init__(self):
        self._lock = threading.Lock()
        self._generation = 0

    def begin(self) -> int:
        with self._lock:
            self._generation += 1
            return self._generation

    def current(self, token: int) -> bool:
        with self._lock:
            return self._generation == token


def run_plan(intents, execute, confirm, alive) -> list[Result]:
    results = []
    for intent in intents:
        if not alive():
            results.append(Result(Status.CANCELLED, "Cancelled. Earlier actions are not undone."))
            break
        if intent.confirmation and not confirm(intent):
            results.append(Result(Status.BLOCKED, "Not confirmed. Nothing was clicked or typed for this step."))
            break
        if not alive():
            results.append(Result(Status.CANCELLED, "Cancelled before dispatch."))
            break
        try:
            result = execute(intent, alive)
        except Exception:
            result = Result(Status.FAILED, "The action adapter failed. Check its state before retrying; no automatic repeat will occur.")
        results.append(result)
        if result.status != Status.VERIFIED:
            break  # An opened Settings page/accepted event is not a completed prerequisite.
    return results
