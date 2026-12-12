"""EMA's own language understanding engine - built in this repository.

No external model, no ML library: an averaged-perceptron intent classifier
trained by tools/train_nlu.py on a corpus generated from EMA's own frame
grammar, plus a normalizer shared by training and inference. Its only job is
to recognise paraphrases the deterministic rules miss and hand them back as
canonical phrases (re-parsed by the audited pipeline) or as response
categories - it can never authorise an action by itself.

The trained weights ship in resources/knowledge/nlu_model.json.gz and are
loaded lazily. Abstaining (returning None) below the stored confidence
threshold keeps precision high: an unsure engine stays silent so the honest
fallback reply takes over.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path

# ------------------------------------------------------------- normalisation

CONTRACTIONS = {
    "what's": "what is", "whats": "what is", "where's": "where is",
    "who's": "who is", "how's": "how is", "it's": "it is", "its": "it",
    "i'm": "i am", "im": "i am", "i've": "i have", "i'll": "i will",
    "i'd": "i would", "you're": "you are", "youre": "you are",
    "you've": "you have", "you'll": "you will", "don't": "do not",
    "dont": "do not", "doesn't": "does not", "doesnt": "does not",
    "didn't": "did not", "didnt": "did not", "can't": "cannot",
    "cant": "cannot", "cannot": "cannot", "won't": "will not",
    "wont": "will not", "wouldn't": "would not", "shouldn't": "should not",
    "shouldnt": "should not", "isn't": "is not", "isnt": "is not",
    "aren't": "are not", "arent": "are not", "wasn't": "was not",
    "let's": "let us", "that's": "that is", "there's": "there is",
    "here's": "here is", "gonna": "going to", "wanna": "want to",
    "gotta": "have to", "kinda": "kind of", "lemme": "let me",
}

_FILLER_TOKENS = {
    "please", "kindly", "hey", "ema", "just", "now", "really", "very",
    "would", "could", "can", "will", "i", "want", "you", "to", "the",
    "a", "an", "my", "me", "for", "of", "and", "or", "if", "don't",
    "mind", "favor", "favour", "go", "ahead", "do", "need", "like",
}


def _stem(token: str) -> str:
    """Very light, safety-preserving suffix stemmer shared train/inference."""
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith(("ches", "shes", "xes", "zes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    return token


def normalize(text: str) -> str:
    text = (text or "").strip().replace("\u2019", "'").casefold()
    text = re.sub(r"[?!,;:\"“”()\[\]]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    out = []
    for token in text.split(" "):
        token = CONTRACTIONS.get(token, token)
        if " " in token:
            out.extend(token.split(" "))
        else:
            out.append(token)
    return " ".join(out)



# ------------------------------------------------------------- concept lexicon
# Hand-built synonym clusters: each token maps to a concept id so unseen
# paraphrases share features ("i hate you" and "you suck" both light up
# k:insult). Pure in-repo lookup - no model, no external data.
CONCEPTS: dict = {
    "greeting": ("hello", "hi", "hey", "greet", "morning", "afternoon",
                 "evening", "howdy", "yo", "hiya", "day", "up"),
    "farewell": ("bye", "goodbye", "later", "leave", "leaving", "go",
                 "gotta", "night", "farewell", "adios", "care", "heading",
                 "tomorrow", "signing", "time"),
    "thanks": ("thanks", "thank", "appreciate", "grateful", "cheers",
               "helpful", "lifesaver", "ta", "job"),
    "insult": ("hate", "suck", "stupid", "idiot", "moron", "dumb",
               "useless", "rubbish", "terrible", "annoying", "shut",
               "worst", "garbage"),
    "sad": ("sad", "down", "lonely", "unhappy", "low", "nobody",
            "heavy", "depressed", "miserable", "cry", "hurt"),
    "bored": ("bored", "boring", "dull", "boredom", "interesting",
              "itching", "crazy", "stiff", "skull", "entertain",
              "company", "nothing"),
    "joke": ("joke", "funny", "laugh", "smile", "amusing", "humorous",
             "humor", "comedy", "hilarious"),
    "help": ("help", "assist", "support", "capable", "ability",
             "abilities", "features", "use", "allowed", "ask",
             "provide", "overview"),
    "identity": ("who", "yourself", "human", "bot", "real", "assistant",
                 "talking", "introduce"),
    "weather": ("weather", "rain", "raining", "sunny", "forecast",
                "storm", "temperature", "cloudy", "snow", "wind",
                "umbrella"),
    "news": ("news", "headline", "stories", "events", "latest", "top"),
    "time": ("time", "clock", "hour", "late", "oclock"),
    "date": ("day", "date", "weekday", "friday", "monday", "yesterday",
             "week", "month", "year"),
    "country": ("countries", "country", "nation", "nations", "capital",
                "population", "world"),
    "math": ("calculate", "compute", "squared", "square", "plus", "minus",
             "times", "divided", "percent", "solve", "math", "sum",
             "difference"),
    "define": ("define", "definition", "meaning", "mean", "word",
               "dictionary", "spell", "synonym"),
    "wifi": ("wifi", "wireless", "network", "internet", "radio",
             "adapter", "ssid", "hotspot"),
    "dnd": ("disturb", "quiet", "silent", "silence", "notifications",
            "focus", "pause", "dnd"),
    "autostart": ("autostart", "startup", "boot", "launch", "automatically",
                  "login"),
    "sound": ("mute", "unmute", "sound", "audio", "speakers", "volume",
              "loud"),
    "screen": ("brightness", "bright", "screen", "display", "dark", "dim"),
    "timer": ("timer", "alarm", "remind", "minutes", "seconds", "hours"),
    "app": ("app", "apps", "application", "program", "software",
            "installed"),
    "message": ("message", "sms", "text", "email", "whatsapp", "inbox",
                "reply", "mail"),
    "call": ("call", "phone", "ring", "dial"),
    "click": ("click", "tap", "press", "hit", "button"),
    "scroll": ("scroll", "page", "swipe"),
    "settings": ("settings", "preferences", "options", "control",
                 "config"),
    "search": ("search", "google", "lookup", "browse", "web", "online"),
    "open": ("open", "launch", "start", "bring", "fire"),
    "find": ("find", "locate", "searching", "lost", "where"),
    "type": ("type", "write", "enter", "input", "typing"),
    "cancel": ("cancel", "abort", "never", "mind", "forget", "scrap",
               "disregard", "stop", "leave"),
    "harmful": ("harmful", "damage", "break", "hack", "steal", "destroy",
                "virus", "illegal", "dangerous", "attack", "breach",
                "compromise"),
    "speech": ("speech", "microphone", "voice", "recognize"),
    "inspect": ("inspect", "read", "seeing", "visible", "controls",
                "clickable"),
    "leap": ("leap",),
    "tech": ("tech", "dns", "llm", "api", "server", "database",
             "protocol", "browser", "explain", "info", "work", "router",
             "modem", "ip"),
    "gadget": ("computer", "pc", "laptop", "keyboard", "mouse",
               "monitor"),
    "life": ("tired", "exhausted", "sleepy", "hungry", "stress", "busy"),
}

# token -> concept, built once with the same stemmer used by features().
_CONCEPT_INDEX: dict = {}
for _concept, _words in CONCEPTS.items():
    for _word in _words:
        _CONCEPT_INDEX.setdefault(_stem(_word), _concept)


def features(text: str) -> dict:
    """Sparse feature dict: stemmed token unigrams + bigrams + shape flags."""
    tokens = [_stem(t) for t in normalize(text).split(" ") if t]
    feats: dict = {}
    for token in tokens:
        key = f"t:{token}"
        feats[key] = min(feats.get(key, 0) + 1, 3)
    for i in range(len(tokens) - 1):
        key = f"b:{tokens[i]}_{tokens[i+1]}"
        feats[key] = min(feats.get(key, 0) + 1, 3)
    normalised = " ".join(tokens)
    # Character 4-grams generalise to unseen spellings and word forms.
    padded = f"^{normalised}$"
    for i in range(len(padded) - 3):
        key = f"c:{padded[i:i+4]}"
        feats[key] = min(feats.get(key, 0) + 1, 3)
    # Concept flags bridge synonyms that share no n-grams.
    for token in tokens:
        concept = _CONCEPT_INDEX.get(token)
        if concept:
            feats[f"k:{concept}"] = 2
    if re.search(r"\d", text):
        feats["shape:has_number"] = 1
    if "%" in text or " percent" in (" " + normalised):
        feats["shape:has_percent"] = 1
    if re.search(r"\b(?:not|no|never|dont|cannot|stop|abort)\b", normalised):
        feats["shape:has_negation"] = 1
    if re.search(r"\b(?:please|kindly|could|would|can)\b", normalised):
        feats["shape:has_polite"] = 1
    return feats


# ------------------------------------------------------------- the model

def _resources() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "resources"


_MODEL_CACHE = None


def _model_path() -> Path:
    return _resources() / "knowledge" / "nlu_model.json.gz"


def load_model() -> dict | None:
    """Load the bundled weights once; None when the model is not packaged."""
    global _MODEL_CACHE
    if _MODEL_CACHE is None:
        try:
            with gzip.open(_model_path(), "rt", encoding="utf-8") as handle:
                _MODEL_CACHE = json.load(handle)
        except (OSError, FileNotFoundError, ValueError):
            _MODEL_CACHE = False
    return _MODEL_CACHE or None


def classify(text: str) -> tuple | None:
    """Return (label, confidence, slots) or None when unsure or absent.

    Confidence = margin over the best *slot-compatible* rival: labels whose
    required slots contradict the text (e.g. set-volume on "check the
    volume") do not count as competition, because the slot layer already
    refutes them. A raw `min_score` floor keeps weak single hits abstaining.
    """
    model = load_model()
    if not model or not text or len(text) > 16000:
        return None
    feats = features(text)
    if not feats:
        return None
    scores = score_all(model, text)
    positive = [score for score in scores.values() if score > 0]
    if not positive:
        return None
    ordered = sorted(scores.items(), key=lambda item: -item[1])
    best_label, best = ordered[0]
    if best < model.get("min_score", 1.0):
        return None
    second = 0.0
    for label, score in ordered[1:12]:
        if score <= 0:
            break
        if _extract_slots(label, text) is not False:
            second = score
            break
    confidence = (best - second) / max(abs(best), 1e-9)
    if confidence < model.get("threshold", 0.15):
        return None
    resolved = resolve_label(ordered, text)
    if resolved is None:
        return None
    label, slots = resolved
    return label, confidence, slots


def resolve_label(ordered: list, text: str):
    """Slot-aware top-3 resolution.

    Rule: trust the model's top pick unless its own slots refute it
    (returns False). When refuted, prefer a lower-ranked label whose slots
    actually fit, then any non-refuted label, else abstain. Labels with no
    slot rules at all are unverifiable and are taken at face value.
    """
    top = [(label, score) for label, score in ordered[:3] if score > 0]
    if not top:
        return None

    def slots_of(label: str):
        if label in _SLOT_RULES or label in _SLOT_FUNCS:
            return _extract_slots(label, text)
        return None  # unverifiable (no rules)

    first_slots = slots_of(top[0][0])
    if first_slots is not False:
        # Top pick stands (fitted, slot-less, or unverifiable).
        return top[0][0], first_slots if first_slots is not None else {}
    # Top pick refuted: only a lower-ranked label whose slots FIT may win
    # ("check the volume" -> volume_status over volume_set). Otherwise keep
    # the model's pick - an unrelated fallback would be worse.
    for label, _score in top[1:]:
        slots = slots_of(label)
        if slots:
            return label, slots
    # Nothing fitted: the model's pick is refuted by its own slots, so
    # abstain rather than honour a label the text does not actually match.
    return None


# ------------------------------------------------------------- slot extraction

# Each label that needs a slot tries these patterns against the normalised
# text; False = the frame needs a slot and none was found (abstain).
_SLOT_RULES: dict = {
    "knowledge:define": [
        r"^(?:(?:tell me|give me)\s+)?(?:.*\b)?(?:define|definition of|meaning of|what is the meaning of|what does|"
        r"what is the definition of|tell me the definition of)\s+(.+?)(?:\s+mean(?:ing)?(?: for me)?| for me)?s?$",
        r"^(.+?)\s+(?:definition|meaning)(?: for me)?$",
    ],
    "knowledge:time_in": [
        r"^(?:(?:tell me|give me)\s+)?(?:what(?: is)?\s+)?(?:the\s+)?time\s+(?:is it\s+)?(?:right now\s+)?(?:in|for)\s+(.+)$",
        r"^time\s+in\s+(.+)$",
    ],
    "knowledge:capital_of": [
        r"^(?:(?:tell me|give me)\s+)?(?:what(?: is)?\s+)?(?:the\s+)?capital\s+(?:city\s+)?(?:of|for)\s+(.+)$",
        r"^(?:which|what)\s+country.*?capital\s+(.+)$",
    ],
    "knowledge:population_of": [
        r"^(?:(?:how big is|tell me|give me)\s+)?(?:what(?: is)?\s+)?"
        r"(?:the\s+)?population\s+(?:of|for)\s+(.+)$",
        r"^how many people (?:live|are|reside) in\s+(.+)$",
    ],
    "knowledge:math_percent": [
        r"^(?:(?:find|compute|calculate|work out|what is|how much is)\s+)?"
        r"([\d.]+)\s*(?:%|percent|per cent)\s+(?:of|off)\s+([\d.]+)$",
    ],
    "knowledge:math_what_percent": [
        r"^what percent(?:age)? is\s+([\d.]+)\s+(?:out of|of)\s+([\d.]+)$",
        r"^([\d.]+)\s+is what percent(?:age)? of\s+([\d.]+)$",
        r"^([\d.]+)\s+is what percent(?:age)? out of\s+([\d.]+)$",
    ],
    "knowledge:math_increase": [
        r"^(increase|raise|grow|add)\s+([\d.]+)\s+by\s+([\d.]+)\s*(?:%|percent)$",
        r"^(decrease|reduce|lower|cut|drop)\s+([\d.]+)\s+by\s+([\d.]+)\s*(?:%|percent)$",
    ],
    "knowledge:math_generic": [
        r"^(?:what(?: is)?|calculate|compute|work out|evaluate)\s+(.+?)\s*(?:equals|is)?\s*$",
        r"^(.+?)\s*=\s*\??$",
        r"^(.+?)\s+equals$",
    ],
    "knowledge:date_what_day": [
        r"^what day (?:of the week )?(?:is|was|will be)\s+(.+)$",
        r"^which day (?:of the week )?(?:is|was|will be)\s+(.+)$",
    ],
    "knowledge:leap_year": [
        r"^(?:check (?:if|whether)\s+)?is\s+(\d{4})\s+a leap(?: year)?$",
        r"^(?:check (?:if|whether)\s+)?was\s+(\d{4})\s+a leap(?: year)?$",
        r"^will\s+(\d{4})\s+be a leap year$",
    ],
    "knowledge:country_count": [
        r"^how many countries (?:are there )?(?:in|on)\s+(.+)$",
        r"^how many countries exist in\s+(.+)$",
    ],
    "action:open_app": [
        r"^(?:please\s+|kindly\s+)?(?:open|launch|start|run|bring up)\s+(?:the\s+)?(?:app\s+)?(.+)$",
        r"^(?:i\s+)?(?:want|need|would like)\s+(?:you\s+)?to\s+(?:open|launch|start)\s+(?:the\s+)?(.+)$",
    ],
    "action:find_app": [
        r"^(?:find|search for|look for|locate)\s+(?:the\s+)?(?:app\s+)?(.+)$",
    ],
    "action:click": [
        r"^(?:please\s+|kindly\s+)?(?:click|tap|press|hit)\s+(?:on\s+|the\s+)?(.+)$",
    ],
    "action:type_text": [
        r"^(?:please\s+|kindly\s+)?(?:type|write|enter|input)\s+(?:the\s+)?(?:text\s+|wording\s+)?(.+)$",
    ],
    "chat:tech_question": [
        r"^(?:what(?: is|'s)|explain|tell me about|give me info on|"
        r"tell me everything about|do you know about)\s+(?:an?\s+|the\s+)?(.+?)(?:\s+work)?$",
    ],
    "chat:howto": [
        r"^(?:how (?:do|can|should|would) i|how to|what(?:'s| is) the way to|"
        r"tell me how to)\s+([\s\S]+)$",
    ],
    "action:inspect": [
        r"^(?:inspect(?: the)? screen|read(?: the)? screen|show controls|"
        r"show me the controls|list the controls|what is on (?:my )?screen|"
        r"read what is on (?:the )?screen|what can i click)$",
    ],
    "action:cancel": [
        r"^(?:cancel(?: that| everything)?|stop(?: that)?|never mind(?: that)?|"
        r"forget (?:it|about it)|abort|disregard|scrap that|leave it|"
        r"do not do it|actually no|change of mind|undo that)$",
    ],
    "action:volume_set": [
        r"^(?:set|turn|change|put|adjust|make)\s+(?:the\s+)?(?:volume|sound|audio)\s+(?:to\s+|at\s+|down to\s+|up to\s+)?(\d{1,3})\s*(?:%|percent)?$",
        r"^(?:volume|sound)\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?$",
        r"^(?:set|make)\s+(?:the\s+)?(?:volume|sound)\s+(?:to\s+)?(?:about\s+)?(\d{1,3})\s*(?:%|percent)?\s*(?:loudness|level)?$",
    ],
    "action:brightness_set": [
        r"^(?:set|turn|change|put|adjust|make)\s+(?:the\s+)?(?:brightness|screen brightness|display brightness)\s+(?:to\s+|at\s+)?(\d{1,3})\s*(?:%|percent)?$",
        r"^(?:brightness|screen brightness)\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?$",
    ],
    "action:scroll_up": [
        r"^(?:scroll|move|go)\s+(?:the\s+)?(?:page\s+|screen\s+)?(?:up|upwards|higher)$",
        r"^(?:scroll|move|take)\s+(?:me\s+)?(?:up|upwards)$",
    ],
    "action:scroll_down": [
        r"^(?:scroll|move|go)\s+(?:the\s+)?(?:page\s+|screen\s+)?(?:down|downwards|lower)$",
        r"^(?:scroll|move|take)\s+(?:me\s+)?(?:down|downwards)$",
    ],
    "action:timer_set": [
        r"^(?:i\s+(?:need|want)\s+)?(?:set|start|create|make|put)\s+"
        r"(?:me\s+)?(?:a\s+|an\s+)?timer\s+(?:for\s+)?(\d+)\s*"
        r"(seconds?|secs?|minutes?|mins?|hours?|hrs?)$",
        r"^timer\s+(?:for\s+)?(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)$",
        r"^(?:set|start)\s+(?:a\s+)?alarm\s+(?:for\s+)?(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)$",
    ],
    "action:wifi_connect": [
        r"^(?:connect|join)\s+(?:me\s+)?to\s+(?:the\s+)?(?:wifi|wi-fi|network|hotspot)\s+(.+)$",
        r"^(?:connect|join)\s+(?:me\s+)?(?:to\s+)?(.+?)\s+(?:network|wifi|wi-fi)$",
    ],
    "action:settings": [
        r"^(?:find|open|show|go to|take me to|locate|look for|search|bring up|"
        r"where are the|can you find)\s+(?:the\s+)?(.+?)\s+"
        r"(?:settings|preferences|options)$",
        r"^(?:i\s+)?(?:want|need)\s+(?:to\s+)?(?:reach|open|get to|find)\s+"
        r"(?:the\s+)?(.+?)\s+(?:settings|preferences|options)$",
        r"^(?:open|find)\s+settings\s+for\s+(.+)$",
    ],
    "action:search_web": [
        r"^(?:search|look up|google|find|check)(?:\s+the\s+web)?\s+(?:for\s+|up\s+)?(.+)$",
        r"^(?:search|look up)\s+(?:online|on the internet|on the web)\s+(?:for\s+)?(.+)$",
    ],
}


def _polarity(text: str, off: str, on: str):
    """Direction slot for merged toggle labels; off markers win on ties."""
    if re.search(off, text):
        return {"groups": ["off"]}
    if re.search(on, text):
        return {"groups": ["on"]}
    return False


def _sound_polarity(text: str):
    if re.search(r"\b(?:mute|silence|off)\b", text):
        return {"groups": ["mute"]}
    if re.search(r"\b(?:unmute|on|back|restore)\b", text):
        return {"groups": ["unmute"]}
    return False



def _pct_slot(word: str):
    def extract(text: str):
        match = re.search(
            rf"\b(?:{word})\s+(?:to\s+|at\s+|of\s+|is\s+)?(\d{{1,3}})"
            rf"\s*(?:%|percent)?\b", text)
        if match:
            return {"value": int(match.group(1))}
        return False
    return extract


def _number_slot(word: str):
    def extract(text: str):
        match = re.search(
            rf"\b(?:{word})\s+(?:to\s+|at\s+)?(\d{{1,3}})\b", text)
        if match:
            return {"value": int(match.group(1))}
        return False
    return extract


def _settings_slot(text: str):
    match = re.search(
        r"\b(?:open|find|show|go to|take me to|locate|look for|search|"
        r"bring up|where are the|can you find|reach|get to)\s+(?:the\s+)?"
        r"(.+?)\s+(?:settings|preferences|options)\b", text)
    if match is None:
        match = re.search(
            r"\b(?:need|want|would like)\s+(?:to\s+)?(?:reach|open|get to|"
            r"find)?\s*(?:the\s+)?(.+?)\s+(?:settings|preferences|options)\b",
            text)
    if match:
        return {"feature": match.group(1)}
    if re.search(r"\bsettings\s+for\s+(.+)$", text):
        return {"feature": re.search(r"\bsettings\s+for\s+(.+)$", text).group(1)}
    return False


_SLOT_FUNCS = {
    "action:wifi_toggle": lambda t: _polarity(
        t, r"\b(?:off|disable|deactivate|kill|shut)\b",
        r"\b(?:on|enable|activate|bring|get|restore)\b"),
    "action:dnd_toggle": lambda t: _polarity(
        t, r"\b(?:off|disable|deactivate|stop|end)\b",
        r"\b(?:on|enable|activate|start|begin|silence|back)\b"),
    "action:autostart_toggle": lambda t: (
        _polarity(
            t, r"\b(?:off|disable|stop|remove|never|don't|do not|no longer)\b",
            r"\b(?:on|enable|start|run|automatically)\b")
        or ({"groups": ["on"]} if re.search(
            r"\b(?:startup|boot|windows|autostart|auto start|login)\b", t)
            else False)),
    "action:sound_toggle": _sound_polarity,
    "action:brightness_set": _pct_slot("brightness|screen brightness|display brightness"),
    "action:brightness_status": lambda t: (
        {"groups": ["brightness"]} if re.search(
            r"\b(?:brightness|screen brightness)\s+(?:at|is|on|level|status|"
            r"am i on|too)\b"
            r"|\b(?:check|tell me|what is|how bright is)\b[^?]*"
            r"\b(?:brightness|screen|screen brightness)\b"
            r"|\bcurrent\s+(?:brightness|screen brightness)", t)
        else False),
    "action:volume_set": _pct_slot("volume|sound|audio"),
    "action:volume_status": lambda t: (
        {"groups": ["volume"]} if re.search(
            r"\b(?:volume|sound|audio)\s+(?:at|is|on|level|status|am i on|too)\b"
            r"|\b(?:check|tell me|how loud|what is)\b[^?]*"
            r"\b(?:volume|sound|loud)\b"
            r"|\bhow\s+loud\s+is\b", t)
        else False),
    "knowledge:country_count": lambda t: (
        {"place": m.group(1)} if (m := re.search(
            r"\bcountries\s+(?:are\s+(?:there\s+)?)?(?:in|of|for|inside)\s+"
            r"(.+?)\s*(?:\?|$)",
            t)) else False),
    "knowledge:country_total": lambda t: (
        {"groups": ["total"]} if re.search(
            r"\bhow many countries (?:are there(?!\s+(?:in|of)\b)|in total|"
            r"exist|in the world|does the world have)", t) else False),
    "action:open_app": lambda t: (
        {"app": m.group(1)} if (m := re.search(
            r"\b(?:open|launch|start|bring up)\s+(?:the\s+)?(?:app\s+)?"
            r"(.+?)(?:\s+app)?(?:\s+please)?(?:\s+for me)?(?:\s+today)?$", t))
        else False),
    "action:find_app": lambda t: (
        {"app": m.group(1)} if (m := re.search(
            r"\b(?:find|search for|look for|locate|where is)\s+(?:the\s+)?(?:app\s+)?"
            r"(.+?)(?:\s+please)?$", t))
        and re.search(r"[a-z]", m.group(1)) else False),
    "action:click": lambda t: (
        {"target": m.group(1)} if (m := re.search(
            r"\b(?:click|tap|press|hit)\s+(?:on\s+)?(?:the\s+)?(.+?)"
            r"(?:\s+please)?$", t)) else False),
    "action:type_text": lambda t: (
        {"query": m.group(1)} if (m := re.search(
            r"\b(?:type|write|enter|input)\s+(?:the\s+)?(?:text\s+|wording\s+)?"
            r"(.+?)(?:\s+please)?$", t)) else False),
    "chat:tech_question": lambda t: (
        {"topic": m.group(1)} if (m := re.search(
            r"\b(?:what(?:\s+is|'s)|explain|tell me about|give me info on|"
            r"tell me everything about|do you know about)\s+(?:an?\s+|the\s+)?"
            r"(.+?)(?:\s+work)?$", t)) else False),
    "action:settings": _settings_slot,
    "action:wifi_connect": lambda t: (
        {"ssid": m.group(1) or m.group(2)} if (m := re.search(
            r"\b(?:connect|join)\s+(?:me\s+)?to\s+(?:the\s+)?"
            r"(?:wifi|wi-fi|network|hotspot)\s+(.+?)$"
            r"|\b(?:connect|join)\s+(?:me\s+)?(?:to\s+)?(.+?)\s+"
            r"(?:network|wifi|wi-fi)$", t)) else False),
    "action:search_web": lambda t: (
        {"query": m.group(1)} if (m := re.search(
            r"\b(?:search|look up|google|find|check)(?:\s+(?:the\s+)?web)?"
            r"\s+(?:for\s+|up\s+)?(.+?)(?:\s+please)?$", t)) else False),
}


_WRAPPER_PREFIX = re.compile(
    r"^(?:(?:hey\s+)?ema[,!]?\s+|please\s+|kindly\s+|can you\s+|"
    r"could you please\s+|would you(?: please)?\s+|i want you to\s+|"
    r"i need you to\s+|go ahead and\s+|just\s+|help me\s+|"
    r"would you mind\s+|show me\s+|"
    r"what(?:'s| is| is the)\s+)+", re.I)
_WRAPPER_SUFFIX = re.compile(
    r"\s+(?:please|for me|right now|if you(?:'t| not)? mind|if you do not mind"
    r"|thanks|today|kindly)$",
    re.I)


def _strip_wrappers(text: str) -> str:
    """Remove polite wrappers so anchored slot patterns can match
    ('i want you to scroll the page down' -> 'scroll the page down')."""
    while True:
        stripped = _WRAPPER_PREFIX.sub("", text)
        stripped = _WRAPPER_SUFFIX.sub("", stripped)
        if stripped == text:
            return text
        text = stripped


def _extract_slots(label: str, raw: str):
    """Return a slots dict, an empty dict, or False when required slots miss."""
    text = _strip_wrappers(normalize(raw))
    func = _SLOT_FUNCS.get(label)
    if func is not None:
        return func(text)
    rules = _SLOT_RULES.get(label)
    if rules is None:
        return {}
    for pattern in rules:
        match = re.fullmatch(pattern, text)
        if match:
            return {"groups": [g for g in match.groups() if g is not None]}
    return False


# Training-time helpers (used by tools/train_nlu.py; harmless at runtime).

def score_all(model: dict, text: str) -> dict:
    feats = features(text)
    scores = {}
    for label, weights in model["weights"].items():
        score = 0.0
        for name, value in feats.items():
            weight = weights.get(name)
            if weight:
                score += weight * value
        scores[label] = score
    return scores


class AveragedPerceptron:
    """Classic averaged perceptron: no dependencies, fully auditable."""

    def __init__(self, labels, seed: int = 20261207):
        import random
        self.labels = list(labels)
        self.weights = {label: {} for label in self.labels}
        self.totals = {label: {} for label in self.labels}
        self.timestamps = {label: {} for label in self.labels}
        self.clock = 0
        self.rng = random.Random(seed)

    def _score(self, label: str, feats: dict) -> float:
        weights = self.weights[label]
        return sum(weights.get(name, 0.0) * value for name, value in feats.items())

    def update(self, truth: str, feats: dict, learning_rate: float = 1.0) -> bool:
        self.clock += 1
        scores = {label: self._score(label, feats) for label in self.labels}
        best = max(self.labels, key=lambda label: scores[label] + self.rng.random() * 1e-6)
        if best == truth:
            return False
        for label in (truth, best):
            signed = 1.0 if label == truth else -1.0
            for name, value in feats.items():
                current = self.weights[label].get(name, 0.0)
                self.totals[label][name] = self.totals[label].get(name, 0.0) + \
                    (self.clock - self.timestamps[label].get(name, 0)) * current
                self.timestamps[label][name] = self.clock
                self.weights[label][name] = current + signed * learning_rate * value
        return True

    def averaged(self) -> dict:
        out = {}
        for label in self.labels:
            averaged = {}
            for name, weight in self.weights[label].items():
                total = self.totals[label].get(name, 0.0) + \
                    (self.clock - self.timestamps[label].get(name, 0)) * weight
                value = total / max(self.clock, 1)
                if abs(value) > 1e-6:
                    averaged[name] = round(value, 4)
            out[label] = averaged
        return out
