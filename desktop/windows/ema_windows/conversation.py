"""Offline conversational layer for the Windows desktop shell.

When no action, knowledge or device command matches, EMA still answers like
a digital assistant: it recognises social remarks, explains what it can do,
answers honestly about live information it does not have (and points at the
reviewed web search), and refuses harmful requests calmly. Every reply is a
fixed offline string - no model, no network. Patterns are full matches only
so a conversational reply can never swallow a device command.
"""
from __future__ import annotations

import re
import zlib

# --------------------------------------------------------------- helpers

def _normalize(raw: str) -> str:
    # Keep "can you ..." intact: the capability and request patterns match on it
    # (core.parse already stripped polite prefixes before action verbs).
    text = raw.strip().replace("\u2019", "'")
    text = re.sub(r"^(?:hey ema[, ]+|ema[, ]+)", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip().rstrip("?!. ")
    return text.casefold()


def _pick(text: str, options: list) -> str:
    """Deterministic variety: stable across runs, no randomness in tests."""
    return options[zlib.crc32(text.encode("utf-8")) % len(options)]


GREETINGS = [
    "Hello. What can I help you with?",
    "Hi. Ask me anything about this computer, or say help for examples.",
    "Hey. I'm ready - type or speak a request.",
]

HOW_ARE_YOU = [
    "I'm running fully offline on this computer, so I'm doing well. What do you need?",
    "All good - everything I do stays on this machine. What can I help with?",
]

THANKS = [
    "You're welcome.",
    "Happy to help.",
    "Anytime. What's next?",
]

BYE = [
    "Goodbye. I'll stay ready for your next command.",
    "Bye. Your transcript stays here until you close the window.",
]

JOKE_SET = [
    "Why did the developer go broke? Because he used up all his cache.",
    "I would tell you a UDP joke, but you might not get it.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
]

BORED = [
    "Sorry you're bored - I can tell you a joke (say: tell me a joke), set a timer, or you can say search web for something to read after reviewing it.",
    "Let's fix that: say tell me a joke, or give me a task on this computer.",
]

SAD = [
    "I'm sorry you're feeling that way. I'm a small offline assistant, but I'm here - ask me for a joke, a calculation, or anything on this computer.",
    "That sounds hard. I can't give advice like a person would, but I can keep you company - say tell me a joke.",
]

LOVE = [
    "That's kind of me said back to you - I'm an offline program, but I appreciate it.",
    "Thanks! I'm just software on this computer, but I'll keep helping.",
]

INSULT = [
    "I'll take that as frustration with a limit, not with me. Tell me what failed and I'll try another way.",
    "Understood. If something didn't work, say what you asked for and I'll see what I can do.",
]

PURPOSE = [
    "I'm EMA: a local-first assistant for this computer. I act only on goals you review, answer from bundled offline data, and never send your words anywhere.",
    "My purpose is to control this Windows computer safely on your behalf and answer questions from offline data - with review before anything changes.",
]

CAPABILITY = [
    "I understand: opening and finding apps, inspecting and controlling a selected window, typing, clicking, scrolling, volume, brightness, Wi-Fi and Do Not Disturb, timers, settings, offline knowledge (dates, math, world clock, countries, dictionary) and reviewed web searches. Say help for the full list.",
    "On this computer I can launch apps, drive the screen you select, change volume/brightness, toggle Wi-Fi and Do Not Disturb, run timers, answer offline questions, and open a reviewed web search. Say help for examples.",
]

CAPABILITY_SHORT = (
    "I can control this computer (apps, screen, settings, timers, Wi-Fi, Do Not Disturb), "
    "answer offline knowledge questions, and open a reviewed web search for anything that "
    "needs the internet. Say help for examples."
)

MESSAGES_REPLY = (
    "Sending messages or making calls needs your phone's apps, so that's the Android edition's "
    "job - this Windows build only controls this computer. If you have the desktop app installed, "
    "say open <app> and I'll launch it for your review."
)

CALL_REPLY = (
    "I can't place phone calls from this computer. The Android edition handles calls and SMS; "
    "here I can open an installed communication app for you - say open <app>."
)

HARMFUL_REPLY = (
    "No. I won't help harm people or break into accounts or systems. I can help with "
    "legitimate tasks on this computer - apps, files you own, settings and information."
)

EXTERNAL_REPLY = (
    "That needs live information, and I'm offline by design - I won't guess. "
    "Say search web for <topic> and review it first, and I'll open it in a window."
)

WHY_LIMIT = (
    "I'm a bounded offline assistant: everything I know is bundled on this computer and every "
    "change goes through your review. That keeps me fast and private, but it means live or "
    "open-ended topics need a reviewed web search (search web for ...). Say help to see what "
    "I understand directly."
)

NOT_SURE = (
    "I'm not sure what to do with that one. I understand commands for this computer "
    "(apps, screen, settings, Wi-Fi, Do Not Disturb, timers) and offline knowledge questions - "
    "say help for examples, or search web for <question> to open a reviewed web search."
)

NO_BATTERY = "I couldn't find a battery on this machine - it looks like a desktop."

TECH_GLOSSARY = {
    "bluetooth": "Bluetooth is a short-range wireless standard for connecting devices like "
                 "headsets, mice and phones over a few metres.",
    "wifi": "Wi-Fi is the wireless networking standard that connects your devices to the "
            "internet and each other over radio waves.",
    "wi-fi": "Wi-Fi is the wireless networking standard that connects your devices to the "
             "internet and each other over radio waves.",
    "vpn": "A VPN (Virtual Private Network) sends your internet traffic through an encrypted "
           "tunnel so your network and the websites see less of what you do.",
    "dnd": "Do Not Disturb holds notifications in the notification center instead of showing "
           "banners and sounds. I can turn it on or off for you.",
    "do not disturb": "Do Not Disturb holds notifications in the notification center instead "
                      "of showing banners and sounds. I can turn it on or off for you.",
    "ip": "An IP address is the numeric label a device uses to reach others on a network or "
          "the internet.",
    "dns": "DNS translates website names into the numeric addresses computers connect to.",
    "router": "A router forwards traffic between your local network and the internet.",
    "firewall": "A firewall decides which network traffic is allowed to reach your computer.",
    "encryption": "Encryption scrambles data so only someone with the right key can read it.",
    "malware": "Malware is any software written to damage, spy on or take control of your device.",
    "ai": "AI means software that mimics abilities like understanding language. I'm EMA: I use "
          "deterministic offline logic and bundled data, not a chat model.",
    "chatbot": "A chatbot replies to conversation by matching your words to rules or a language "
               "model. I'm closer to a rule-based assistant with a real offline knowledge base.",
    "llm": "An LLM (Large Language Model) is the kind of AI behind chat assistants; it generates "
           "text from patterns. I don't run one - my answers come from bundled data and code.",
    "internet": "The internet is the global network of connected computers that exchange "
                "information. I work without it; for live things say search web for ...",
}

LIVE_PATTERN = re.compile(
    r"^(?:what(?:'s| is)?|tell me|give me|show me|get me|any|whats)?\s*"
    r"(?:the\s+|today'?s?\s+)*"
    r"(?:weather|forecast|news|headlines|sports? score|scores|"
    r"stock (?:price|market|prices)|share price|exchange rate|currency rate|traffic|"
    r"who won|winning team|latest (?:news|updates?)|current (?:news|events))\b.*$",
    re.I)


def reply_for_label(label: str, slots: dict | None = None) -> str | None:
    """Reply for an NLU-routed chat label using the same audited variant
    lists as the full-match layer (never invents new answer text)."""
    slots = slots or {}
    seed = slots.get("topic") or slots.get("query") or label
    direct = {
        "chat:greeting": GREETINGS,
        "chat:farewell": BYE,
        "chat:thanks": THANKS,
        "chat:joke": JOKE_SET,
        "chat:identity": PURPOSE,
        "chat:mood_bored": BORED,
        "chat:mood_sad": SAD,
        "chat:insult": INSULT,
        "chat:limit": WHY_LIMIT,
        "chat:messages": MESSAGES_REPLY,
        "chat:call": CALL_REPLY,
        "chat:harmful": HARMFUL_REPLY,
        "chat:weather_live": EXTERNAL_REPLY,
        "chat:news_live": EXTERNAL_REPLY,
    }
    options = direct.get(label)
    if options is not None:
        if isinstance(options, str):
            options = [options]
        return _pick(seed, options)
    if label == "chat:tech_question":
        topic = (slots.get("topic") or "").casefold()
        for key, entry in TECH_GLOSSARY.items():
            if key and key in topic:
                return entry
        return None
    if label == "chat:howto":
        return ("Tell me the goal directly and I'll act on it after your "
                "review - for example 'open Notepad' or 'set volume to 40 "
                "percent'. Say help for the full list, or search web for "
                "your question to open a reviewed web search.")
    return None


def reply(raw: str) -> str | None:
    """Return a conversational reply, or None when nothing matches."""
    if not raw or len(raw) > 16000:
        return None
    text = _normalize(raw)
    if not text:
        return None

    # Pure social remarks (full matches only - never swallow a command).
    if re.fullmatch(r"(?:hi(?: there)?|hello(?: there)?|hey(?: there)?|yo(?: there)?|howdy|"
                    r"greetings|good (?:morning|afternoon|evening)|morning|afternoon|evening|"
                    r"hiya|hola|salaam|asalamu|welcome)[\s!.,]*", text):
        return _pick(text, GREETINGS)
    if re.fullmatch(r"(?:how are you|how('s| is) it going|how do you do|how('s| is) everything|"
                    r"you (?:ok|okay|fine|good|alright)|what('s| is) up|sup|how have you been)[\s?!.]*",
                    text):
        return _pick(text, HOW_ARE_YOU)
    if re.fullmatch(r"(?:thanks|thank you|thx|thankyou|cheers)[\s\S]*|appreciate (?:it|that)|"
                    r"nice one|well done|good job|"
                    r"you(?:'re| are) (?:great|awesome|cool|amazing|good|the best)[\s!.]*",
                    text):
        return _pick(text, THANKS)
    if re.fullmatch(r"(?:bye+|goodbye|see you|see ya|later|good night|goodnight|take care|"
                    r"catch you later|exit)[\s!.]*", text):
        return _pick(text, BYE)
    if re.fullmatch(r"i (?:love|adore) you(?: so much| ema)?[\s!.]*", text):
        return _pick(text, LOVE)
    if re.fullmatch(r"(?:you(?:'re| are) (?:stupid|dumb|useless|trash|garbage|annoying)|"
                    r"i (?:hate|detest) you|shut up|idiot)[\s!.]*", text):
        return _pick(text, INSULT)
    if re.fullmatch(r"(?:i('m| am) (?:so |very |really )?(?:bored|lonely|sad|tired|stressed)|"
                    r"i feel (?:bored|lonely|sad|down|tired)|cheer me up|keep me company)[\s?!.]*",
                    text):
        return _pick(text, BORED) if "bored" in text or "company" in text else _pick(text, SAD)
    if re.fullmatch(r"(?:tell (?:me )?(?:a |the )?joke|make me laugh|say something funny|"
                    r"crack a joke)[\s!.]*", text):
        return _pick(text, JOKE_SET)

    # Identity, purpose and capability.
    if re.fullmatch(r"(?:who made you|who built you|who created you|who (?:wrote|developed) you|"
                    r"who is your (?:creator|developer|author))[\s?!.]*", text):
        return PURPOSE[0]
    if re.fullmatch(r"(?:what is your (?:purpose|goal)|why (?:were|was) you (?:made|built|created)|"
                    r"what were you (?:made|built|created) for|what('s| is) your (?:purpose|job))[\s?!.]*",
                    text):
        return _pick(text, PURPOSE)
    if re.fullmatch(r"(?:what can you do|what do you do|what are you able to do|what can i ask|"
                    r"capabilities|what do you support|what can i say|help me|what('s| is) this)[\s?!.]*",
                    text):
        return _pick(text, CAPABILITY)
    if re.fullmatch(r"(?:are you (?:a )?(?:real|human|alive|sentient|conscious|person|bot)|"
                    r"are you conscious|do you (?:think|feel|dream|have feelings))[\s?!.]*", text):
        return ("I'm EMA, a program running on this computer. I understand requests with "
                "deterministic logic and answer from bundled offline data - I'm not a person "
                "and I don't run a chat model.")
    if re.fullmatch(r"(?:tell me about yourself|introduce yourself|who are you|what are you|"
                    r"what('s| is) your name|your name)[\s?!.]*", text):
        return ("I'm EMA, the offline assistant for this computer. I control apps and the screen "
                "you select, answer from bundled knowledge, and show you every step for review.")

    # Harmful or impossible requests stay honest and calm.
    if re.fullmatch(r"(?:can|could|do|will|would) you (?:hack|crack|steal|break into|destroy|"
                    r"kill|attack|make|create)(?: [\s\S]*)?|hack [\s\S]*|"
                    r"(?:how|where) (?:do|can) (?:i|you) hack[\s\S]*", text):
        return HARMFUL_REPLY
    if re.fullmatch(r"(?:can|could|do|will|would) you (?:send|write|reply to|post) (?:a |an |the )?"
                    r"(?:message|sms|text|email|whatsapp|dm|chat|notification)s?(?: .*)?[\s?!.]*",
                    text) or re.fullmatch(r"(?:can|could|do) you (?:text|message|email) (?:me |someone|a friend|anyone).*",
                                          text):
        return MESSAGES_REPLY
    if re.fullmatch(r"(?:can|could|do|will|would) you (?:call|phone|dial|rering) [\s\S]*", text):
        return CALL_REPLY

    # Live information: honest refusal plus the reviewed-search path.
    if LIVE_PATTERN.fullmatch(text):
        return EXTERNAL_REPLY

    # Explaining a limit instead of a bare refusal.
    if re.fullmatch(r"(?:why (?:can(?:'?t|not)|couldn'?t|don'?t|do not|does not|didn'?t|did not) you|"
                    r"why (?:do|did) you (?:fail|refuse|not work)|"
                    r"why (?:are|is) you (?:so )?(?:limited|dumb|useless)|what are your limits|"
                    r"why (?:can|could) you not)[\s\S]*", text):
        return WHY_LIMIT

    # Technology glossary (device concepts EMA should explain).
    glossary_key = None
    match = re.fullmatch(r"(?:what(?:'s| is| are)|explain|define|tell me about|do you know about|"
                         r"how does|how do (?:i|you) use) (?:an? |the )?(.+?)(?:\s+work)?[\s?!.]*", text)
    if match:
        candidate = match.group(1).strip()
        candidate = re.sub(r"^(?:a|an|the)\s+", "", candidate)
        if candidate in TECH_GLOSSARY:
            glossary_key = candidate
        elif candidate.rstrip("s") in TECH_GLOSSARY:
            glossary_key = candidate.rstrip("s")
    if glossary_key:
        return TECH_GLOSSARY[glossary_key]

    # Guidance for phrased requests: tell the user how to say it directly.
    match = re.fullmatch(r"(?:how (?:do|can|should|would) i|how to|what(?:'s| is) the way to|"
                         r"tell me how to) ([\s\S]+)", text)
    if match:
        topic = match.group(1).strip()
        if re.search(r"\b(wifi|wi-fi|internet|dnd|do not disturb|bluetooth|volume|brightness|"
                     r"timer|alarm|screenshot|app|notepad|settings)\b", topic):
            return (f"Just say it as a command and I'll show it for your review first: "
                    f"for example 'open Notepad', 'turn on Wi-Fi', 'set timer for 10 minutes'. "
                    f"Your request was '{topic[:120]}' - rephrase it directly, or say help "
                    f"for the list.")
        return ("Tell me the goal directly and I'll act on it after your review - for example "
                "'open Notepad' or 'set volume to 40 percent'. Say help for the full list, or "
                "search web for your question to open a reviewed web search.")

    # Generic can-you: frame what is possible instead of refusing.
    match = re.fullmatch(r"(?:can|could|will|would) you ([\s\S]+)", text)
    if match:
        topic = match.group(1).strip()
        if re.search(r"\b(open|launch|start|click|type|scroll|screenshot|inspect|find|search|"
                     r"volume|brightness|timer|wifi|wi-fi|dnd|settings|apps?)\b", topic):
            return (f"I can try - say it as a command: '{topic[:120]}'. I'll show you the step "
                    f"for review before anything runs.")
        return CAPABILITY_SHORT

    return None


FALLBACK = NOT_SURE
