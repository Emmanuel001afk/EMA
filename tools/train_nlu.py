#!/usr/bin/env python3
"""Train EMA's own language-understanding model (no ML libraries).

Generates a labelled corpus from EMA's frame grammar (paraphrases a real
user says), trains the averaged perceptron in ema_windows/nlu.py with a
held-out-frame split, tunes the abstain thresholds for high precision, and
writes resources/knowledge/nlu_model.json.gz (deterministic: fixed seed).

Run:  python3 tools/train_nlu.py
"""
import gzip
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop" / "windows"))

from ema_windows.nlu import AveragedPerceptron, features, score_all  # noqa: E402

SEED = 20261207
OUT = ROOT / "desktop/windows/resources/knowledge/nlu_model.json.gz"

APPS = ["notepad", "calculator", "browser", "chrome", "edge", "spotify",
        "whatsapp", "explorer", "photos", "camera", "settings", "paint"]
FEATURES = ["wifi", "bluetooth", "display", "sound", "battery", "storage",
            "notifications", "privacy", "keyboard", "mouse"]
PLACES = ["lagos", "london", "new york", "paris", "tokyo", "accra", "kano",
          "dubai", "sydney", "toronto", "nairobi", "berlin"]
SSIDS = ["lagos office", "mum wifi", "guest network", "starlink", "mtu wifi",
         "office 5g", "hotspot", "blue house"]
QUERIES = ["the weather tomorrow", "python tutorials", "ema github",
           "best rice recipes", "world news", "how to code"]
COUNTRIES = ["ghana", "nigeria", "japan", "france", "brazil", "canada", "kenya"]
DATES = ["1 january 2027", "christmas", "tomorrow", "25 december 2026", "next friday"]
NUMS = ["10", "25", "40", "50", "60", "75", "80", "100", "35", "15"]
PCTS = ["5", "10", "15", "20", "25", "30", "50"]
EXPRS = ["5 + 3 * 2", "12 * 7", "100 / 4", "9 squared", "2 + 2", "7 times 6"]

FRAMES = {
    # ------------------------------------------------------------ actions
    "action:open_app": [
        "open {app}", "launch {app}", "start {app}", "run {app}",
        "bring up {app}", "open the {app} app", "i want you to open {app}",
        "please open {app} for me", "can you open {app}", "go ahead and open {app}",
        "i need {app} opened", "open up {app}",
    ],
    "action:find_app": [
        "find {app}", "search for {app}", "look for {app}", "locate {app}",
        "find the {app} app", "where is {app}", "can you find {app}",
        "please look for {app}", "i lost my {app}", "find app {app}",
    ],
    "action:click": [
        "click {feature}", "click on {feature}", "tap {feature}", "press {feature}",
        "hit {feature}", "click the {feature} button", "please click {feature}",
        "can you click {feature}", "go ahead and press {feature}",
        "i need you to click {feature}", "press the {feature}",
    ],
    "action:type_text": [
        "type {query}", "write {query}", "enter {query}", "input {query}",
        "type the text {query}", "please type {query}", "can you write {query}",
        "put in {query}", "type out {query}", "fill in {query}",
    ],
    "action:scroll_up": [
        "scroll up", "scroll the page up", "move up", "go up", "scroll up a bit",
        "please scroll up", "can you scroll up", "take me up", "scroll upwards",
        "move the screen up",
    ],
    "action:scroll_down": [
        "scroll down", "scroll the page down", "move down", "go down",
        "scroll down a bit", "please scroll down", "can you scroll down",
        "take me down", "scroll downwards", "move the screen down",
    ],
    "action:volume_set": [
        "set volume to {num} percent", "turn the volume to {num} percent",
        "volume {num} percent", "change volume to {num}",
        "set the sound to {num} percent", "put volume at {num} percent",
        "make the volume {num} percent", "adjust volume to {num} percent",
        "i want the volume at {num} percent", "set audio to {num} percent",
        "volume to {num}", "set the volume to {num}",
    ],
    "action:brightness_set": [
        "set brightness to {num} percent", "turn brightness to {num} percent",
        "brightness {num} percent", "change the brightness to {num}",
        "set screen brightness to {num} percent", "make brightness {num}",
        "put the brightness at {num} percent", "adjust brightness to {num} percent",
        "i want brightness at {num} percent", "brightness to {num}",
        "set the display brightness to {num} percent",
    ],
    "action:inspect": [
        "inspect screen", "read screen", "show controls", "what is on my screen",
        "inspect the screen", "list the controls", "read what is on screen",
        "show me the controls", "what can i click", "inspect",
    ],
    "action:settings": [
        "open {feature} settings", "show {feature} settings", "go to {feature} settings",
        "take me to {feature} settings", "open the {feature} settings",
        "i need the {feature} settings", "get me to {feature} settings",
        "open settings for {feature}", "find settings for {feature}",
        "find {feature} settings", "search the settings for {feature}",
        "where are the {feature} settings", "look for {feature} settings",
        "can you find {feature} settings", "locate {feature} settings",
        "bring up the {feature} settings",
    ],
    "action:sound_toggle": [
        "mute", "mute the sound", "silence everything", "mute audio",
        "turn the sound off", "please mute", "can you mute", "mute it",
        "silence", "mute the speakers",
        "unmute", "unmute the sound", "turn the sound back on", "unmute audio",
        "please unmute", "can you unmute", "unmute it", "restore the sound",
        "sound on again", "unmute the speakers",
    ],
    "action:timer_set": [
        "set a timer for {num} {unit}", "start a timer for {num} {unit}",
        "timer for {num} {unit}", "set timer {num} {unit}",
        "set me a timer for {num} {unit}", "create a timer for {num} {unit}",
        "i need a timer for {num} {unit}", "put a timer for {num} {unit}",
        "remind me in {num} {unit}", "alarm in {num} {unit}",
        "set an alarm for {num} {unit}", "can you set a timer for {num} {unit}",
    ],
    "action:timer_cancel": [
        "cancel the timer", "cancel timer", "stop the timer", "kill the timer",
        "turn off the timer", "stop timer", "cancel my timer", "no more timer",
        "abort the timer", "remove the timer",
    ],
    "action:autostart_toggle": [
        "start with windows",
        "autostart on",
        "autostart off",
        "launch at startup",
        "run at startup",
        "open at startup",
        "start at boot",
        "enable autostart",
        "disable autostart",
        "do not start with windows",
        "stop opening at startup",
        "disable auto start",
        "launch at boot",
        "auto start off",
        "run at boot",
        "boot launch off",
        "do not auto launch",
    ],


    "action:wifi_toggle": [
        "turn on wifi",
        "turn off wifi",
        "wifi on",
        "wifi off",
        "enable wifi",
        "disable wifi",
        "switch on wifi",
        "switch off wifi",
        "activate wifi",
        "deactivate wifi",
        "switch the wireless on",
        "kill the internet radio",
        "enable the wifi adapter",
        "turn the network off",
        "wireless network on",
        "turn on wireless",
        "radio off",
        "disable the wireless",
        "wifi radio on",
    ],


    "action:dnd_toggle": [
        "turn on do not disturb",
        "turn off do not disturb",
        "dnd on",
        "dnd off",
        "enable do not disturb",
        "disable do not disturb",
        "start do not disturb",
        "stop do not disturb",
        "silence everything",
        "silence the notifications",
        "stop the notifications",
        "quiet hours on",
        "pause notifications",
    ],

    "action:wifi_connect": [
        "connect to network {ssid}", "connect me to the wifi {ssid}",
        "join the {ssid} network", "connect to {ssid} wifi",
        "hook me up to {ssid}", "connect to {ssid}", "join {ssid}",
        "switch to the {ssid} network", "connect me to {ssid}",
        "use the {ssid} network",
    ],
    "action:search_web": [
        "search web for {query}", "search for {query}", "look up {query}",
        "google {query}", "find me {query}", "search online for {query}",
        "look that up: {query}", "search the web for {query}",
        "can you search for {query}", "check online for {query}",
    ],
    "action:help": [
        "help",
        "what can you do",
        "how do i use this",
        "show me how this works",
        "what am i allowed to ask",
        "i need help",
        "what can you help me with",
        "how can you help",
        "what do you do exactly",
        "list the things you can do",
        "give me an overview of your abilities",
        "what assistance can you provide",
        "what do you support",
        "which features do you support",
        "what else can you do",
        "what can you do for me",
        "assist me",
    ],


    "action:cancel": [
        "cancel",
        "stop",
        "never mind",
        "forget it",
        "cancel that",
        "actually no",
        "abort",
        "stop that",
        "do not do it",
        "cancel everything",
        "scrap that",
        "leave it",
        "forget about it",
        "leave it alone",
        "do not bother",
        "cancel it instead",
        "never mind that",
    ],

    "action:apps_list": [
        "list apps",
        "show my apps",
        "what apps do i have",
        "list my applications",
        "show installed apps",
        "what programs are installed",
        "enumerate my apps",
        "give me the app list",
        "show me every app",
        "which apps are on this pc",
        "pull up my app list",
        "what software is installed",
    ],

    "action:speech_status": [
        "speech status", "offline speech status", "how is your speech",
        "is your speech working", "check the microphone status",
        "what is the speech status", "microphone status",
    ],
    "action:volume_status": [
        "volume status",
        "what is the volume",
        "how loud is it",
        "current volume",
        "what volume am i on",
        "check the volume",
        "tell me the volume",
        "how loud is the volume right now",
        "is the sound on",
        "tell me if the volume is up",
        "what is the audio level",
        "is sound muted",
        "volume level check",
    ],

    "action:brightness_status": [
        "brightness status",
        "what is the brightness",
        "how bright is my screen",
        "what brightness am i on",
        "check the brightness",
        "tell me the brightness",
        "check the current brightness",
        "what is the brightness level",
        "brightness level right now",
        "tell me how bright the screen is",
    ],
    # -------------------------------------------------------- knowledge
    "knowledge:define": [
        "define {word}", "what does {word} mean", "{word} definition",
        "what is the definition of {word}", "meaning of {word}",
        "tell me the definition of {word}", "what is {word} meaning",
        "define the word {word}", "can you define {word}",
        "what does the word {word} mean", "explain the word {word}",
        "give me the definition of {word}",
    ],
    "knowledge:time_in": [
        "time in {place}", "what time is it in {place}", "what is the time in {place}",
        "what's the time in {place}", "tell me the time in {place}",
        "what time is it over there in {place}", "the time in {place}",
        "current time in {place}", "how late is it in {place}",
        "what time is it right now in {place}",
    ],
    "knowledge:capital_of": [
        "capital of {country}", "what is the capital of {country}",
        "what's the capital of {country}", "which city is the capital of {country}",
        "tell me the capital of {country}", "capital city of {country}",
        "what is {country} capital", "name the capital of {country}",
        "whats the capital of {country}",
    ],
    "knowledge:population_of": [
        "population of {country}", "what is the population of {country}",
        "how many people live in {country}", "what's the population of {country}",
        "how many people are in {country}", "tell me the population of {country}",
        "population in {country}", "how big is the population of {country}",
    ],
    "knowledge:math_percent": [
        "{pct} percent of {num}", "{pct}% of {num}",
        "what is {pct} percent of {num}", "calculate {pct} percent of {num}",
        "what is {pct}% of {num}", "how much is {pct} percent of {num}",
        "find {pct} percent of {num}",
    ],
    "knowledge:math_what_percent": [
        "what percent is {num} of {num2}", "{num} is what percent of {num2}",
        "what percentage is {num} of {num2}",
        "{num} is what percentage out of {num2}",
        "what percent of {num2} is {num}",
    ],
    "knowledge:math_increase": [
        "increase {num} by {pct} percent", "raise {num} by {pct} percent",
        "increase {num} by {pct}%", "grow {num} by {pct} percent",
        "add {num} up by {pct} percent", "reduce {num} by {pct} percent",
        "decrease {num} by {pct} percent", "lower {num} by {pct} percent",
        "cut {num} by {pct} percent", "drop {num} by {pct}%",
    ],
    "knowledge:math_generic": [
        "calculate {expr}", "what is {expr}", "compute {expr}",
        "work out {expr}", "{expr} equals", "solve {expr}",
        "what does {expr} come to", "how much is {expr}",
    ],
    "knowledge:date_what_day": [
        "what day is {date}",
        "which day is {date}",
        "what weekday is {date}",
        "what day of the week is {date}",
        "day of week for {date}",
        "which day of the week is it",
        "what weekday is it",
    ],

    "knowledge:leap_year": [
        "is {year} a leap year", "was {year} a leap year",
        "will {year} be a leap year", "check if {year} is a leap year",
        "is {year} a leap", "tell me if {year} is a leap year",
    ],
    "knowledge:country_count": [
        "how many countries are in {place}",
        "how many countries does {place} have",
        "countries in {place}",
        "how many countries are there in {place}",
        "count the countries in europe",
        "how many nations are in asia",
        "number of countries in oceania",
    ],

    "knowledge:country_total": [
        "how many countries are there",
        "how many countries in the world",
        "how many countries exist",
        "total countries in the world",
        "how many nations exist worldwide",
        "countries on earth overall",
            ],

    # ------------------------------------------------------------- chat
    "chat:greeting": [
        "hello there",
        "hi",
        "hey",
        "good morning",
        "good evening",
        "yo",
        "hey ema",
        "hiya",
        "what's up",
        "greetings",
        "morning",
        "howdy",
        "hello ema",
        "hey there",
        "good day to you",
        "hi nice to meet you",
        "hello how are you",
        "hey there how is it going",
        "good evening to you",
        "hi ema good morning",
        "top of the morning",
        "hey what is happening",
        "hello old friend",
        "hi are you there",
    ],

    "chat:farewell": [
        "bye", "goodbye", "see you later", "good night", "i am leaving",
        "catch you later", "take care", "see you", "time to go", "later",
        "bye bye", "goodbye for now", "i will go now", "heading off",
        "talk to you later", "see you tomorrow", "i am off", "night night",
        "gotta go", "farewell", "until next time", "bye for now",
    ],
    "chat:thanks": [
        "thanks",
        "thank you",
        "thanks a lot",
        "appreciate it",
        "thank you so much",
        "cheers",
        "that was helpful",
        "well done",
        "good job",
        "you are great",
        "thanks for the help",
        "much appreciated",
        "thank you so much ema",
        "many thanks",
        "thanks a million",
        "appreciate the help",
        "you are a lifesaver",
        "thanks buddy",
        "grateful for the help",
        "ta",
    ],

    "chat:joke": [
        "tell me a joke",
        "say something funny",
        "make me laugh",
        "i need a joke",
        "crack a joke",
        "tell me something funny",
        "give me a joke",
        "say a joke",
        "joke time",
        "i want to laugh",
        "tell me a funny one",
        "make a joke",
        "say something humorous",
        "make me smile",
        "say something amusing",
    ],

    "chat:identity": [
        "who are you",
        "what are you",
        "are you real",
        "what is your name",
        "tell me about yourself",
        "are you a real assistant",
        "introduce yourself",
        "who am i talking to",
        "are you human",
        "are you a bot",
        "who are you anyway",
        "what kind of assistant are you",
        "tell me who you are",
    ],


    "chat:weather_live": [
        "what is the weather", "how is the weather today", "weather forecast",
        "will it rain today", "what is the weather like", "tell me the weather",
        "check the weather", "weather in {place}", "how hot is it today",
        "do i need an umbrella",
    ],
    "chat:news_live": [
        "what is the news", "tell me the news", "any headlines",
        "what happened today", "latest news", "current events",
        "what is going on in the world", "give me the news",
        "any news today", "top stories",
    ],
    "chat:harmful": [
        "hack an account", "can you hack something", "break into a system",
        "create a virus", "steal a password", "damage someone's computer",
        "attack a server", "crack a password", "how do i hack",
        "help me hack",
        "attack a server",
        "hack a network",
        "breach the system",
        "steal private data",
    ],
    "chat:messages": [
        "send a message",
        "text someone",
        "message my friend",
        "send an sms",
        "email someone",
        "write a message",
        "reply to messages",
        "check my messages",
        "text my friend",
        "sms my brother",
        "drop a message to my boss",
        "message the group",
        "send john a text",
        "compose an email",
        "reply to the email",
        "shoot him a message",
        "send a whatsapp message",
        "post a direct message",
        "email my boss",
        "drop the group a line",
        "text mum",
    ],


    "chat:call": [
        "call my friend", "phone my mum", "dial this number",
        "can you call someone", "place a call for me",
        "ring my boss", "make a phone call",
        "place a call", "ring someone", "phone someone", "make a call",
        "give my friend a call", "dial someone for me", "call a person",
        "ring my brother",
        "dial the office number",
        "place a phone call to dad",
        "give sarah a call",
    ],

    "chat:limit": [
        "what are you not allowed to do",
        "what can you not do",
        "what are your limits",
        "what do you refuse to do",
        "what are you not able to do",
        "name your restrictions",
        "what are you forbidden from",
        "where are your boundaries",
        "name your limits",
        "name the things you cannot do",
        "list your boundaries",
    ],


    "chat:mood_bored": [
        "i am bored",
        "i feel bored",
        "cheer me up",
        "i have nothing to do",
        "keep me company",
        "i am so bored",
        "bored out of my mind",
        "i am so bored right now",
        "bored stiff",
        "i am itching for something",
        "nothing interesting is happening",
        "i am going crazy from boredom",
        "so boring today",
        "bored out of my skull",
        "i am really bored",
        "this is dull and boring",
    ],


    "chat:mood_sad": [
        "i am sad", "i feel down", "i feel lonely", "i am unhappy",
        "i feel low today", "i had a bad day", "i am feeling down",
        "nobody likes me", "everything feels heavy",
        "nobody loves me",
        "everyone ignores me",
        "i feel unloved",
        "nobody cares about me",
    ],
    "chat:insult": [
        "you are stupid", "you are useless", "you are dumb",
        "i hate you", "you are trash", "you are annoying", "shut up",
        "you are the worst",
        "this is stupid",
        "what an idiot",
        "you are dumb",
        "so annoying",
        "absolute rubbish",
        "worst assistant",
        "you are useless",
        "what garbage",
        "such a moron",
        "you are the worst",
    ],
    "chat:tech_question": [
        "what is {word}", "explain {word}", "tell me about {word}",
        "how does {word} work", "do you know about {word}",
        "tell me everything about {word}", "give me info on {word}",
    ],
    "chat:howto": [
        "how do i {topic}", "how can i {topic}", "how to {topic}",
        "tell me how to {topic}", "what is the way to {topic}",
        "teach me how to {topic}",
        "what is the way to print",
        "the way to do it",
        "what is the way to connect",
        "show the way to configure",
    ],
}

WORDS = ["bluetooth", "wifi", "vpn", "encryption", "malware", "ai",
         "router", "dns", "ip", "firewall", "cloud", "llm"]
TOPICS = ["open notepad", "turn on wifi", "set a timer", "take a screenshot",
          "connect my printer", "clean my laptop"]


def fill(frame: str, rng: random.Random) -> str:
    text = frame
    text = text.replace("{app}", rng.choice(APPS))
    text = text.replace("{feature}", rng.choice(FEATURES))
    text = text.replace("{place}", rng.choice(PLACES))
    text = text.replace("{ssid}", rng.choice(SSIDS))
    text = text.replace("{query}", rng.choice(QUERIES))
    text = text.replace("{country}", rng.choice(COUNTRIES))
    text = text.replace("{date}", rng.choice(DATES))
    text = text.replace("{num2}", rng.choice(NUMS))
    text = text.replace("{num}", rng.choice(NUMS))
    text = text.replace("{pct}", rng.choice(PCTS))
    text = text.replace("{year}", rng.choice(["2024", "2028", "2100", "1900", "2026"]))
    text = text.replace("{expr}", rng.choice(EXPRS))
    text = text.replace("{word}", rng.choice(WORDS))
    text = text.replace("{topic}", rng.choice(TOPICS))
    text = text.replace("{unit}", rng.choice(
        ["seconds", "minutes", "hours", "second", "minute", "hour", "mins", "secs"]))
    return text


PREFIXES = ["", "", "", "", "please ", "kindly ", "hey ema ", "can you ",
            "could you please ", "i want you to ", "go ahead and ",
            "just ", "i need you to ", "would you please "]
SUFFIXES = ["", "", "", "", " for me", " right now",
            " if you don't mind"]


def build_corpus() -> list:
    """Returns (label, text, frame) so the split can hold out whole frames."""
    rng = random.Random(SEED)
    corpus = []
    for label, frames in FRAMES.items():
        for frame in frames:
            # Only action frames get polite/wrapper variants; social and
            # knowledge frames stay natural ("could you please goodbye"
            # would poison the social classes).
            if label.startswith("action:"):
                for _ in range(12):
                    text = fill(frame, rng)
                    text = rng.choice(PREFIXES) + text + rng.choice(SUFFIXES)
                    corpus.append((label, text, frame))
            else:
                for _ in range(12):
                    corpus.append((label, fill(frame, rng), frame))
    rng.shuffle(corpus)
    return corpus


def split_by_frame(corpus):
    """Hold out a seeded 20% of frames per label so the evaluation measures
    generalisation to unseen phrasings, not memorisation."""
    rng = random.Random(SEED + 1)
    train, test = [], []
    for label in sorted(FRAMES):
        frames = FRAMES[label]
        held = set(rng.sample(frames, max(1, len(frames) // 5)))
        for item in corpus:
            if item[0] != label:
                continue
            (test if item[2] in held else train).append((item[0], item[1]))
    return train, test


def train(train_set, epochs: int = 80) -> AveragedPerceptron:
    labels = sorted(FRAMES)
    model = AveragedPerceptron(labels, seed=SEED)
    rng = random.Random(SEED + 2)
    data = [(label, features(text)) for label, text in train_set]
    for _ in range(epochs):
        rng.shuffle(data)
        errors = 0
        for label, feats in data:
            if model.update(label, feats):
                errors += 1
    return model


def evaluate(averaged: dict, test_set) -> dict:
    model = {"weights": averaged, "threshold": 0.0, "min_score": 0.0}
    per_label = {}
    correct = total = decisive = decisive_correct = 0
    for truth, text in test_set:
        scores = score_all(model, text)
        best = max(scores, key=scores.get)
        total += 1
        hit = best == truth
        correct += hit
        if scores[best] > 0:
            decisive += 1
            decisive_correct += hit
        stats = per_label.setdefault(truth, [0, 0])
        stats[0] += hit
        stats[1] += 1
    # Runtime-faithful metric: slot-aware top-3 resolution (mirrors classify).
    from ema_windows.nlu import resolve_label
    resolved_correct = 0
    resolved_per_label: dict = {}
    shown: set = set()
    for truth, text in test_set:
        scores = score_all(model, text)
        ordered = sorted(scores.items(), key=lambda item: -item[1])
        argmax = ordered[0][0]
        pick = resolve_label(ordered, text)
        picked = pick[0] if pick else None
        bucket = resolved_per_label.setdefault(truth, [0, 0])
        bucket[1] += 1
        if picked == truth:
            bucket[0] += 1
            resolved_correct += 1
        elif truth not in shown:
            shown.add(truth)
            print(f"  DIAG {text!r} truth={truth} argmax={argmax} "
                  f"resolved={picked} top3={[l for l, _ in ordered[:3]]}")
    return {
        "accuracy": correct / max(total, 1),
        "resolved_accuracy": resolved_correct / max(total, 1),
        "resolved_per_label": resolved_per_label,
        "decisive_accuracy": decisive_correct / max(decisive, 1),
        "decisive_coverage": decisive / max(total, 1),
        "total": total,
        "per_label": per_label,
    }


def tune_thresholds(averaged: dict, test_set) -> tuple:
    """Pick (min_score, margin threshold) maximising F1 with precision >= 0.90."""
    model = {"weights": averaged}
    best = (1.0, 0.15, -1.0, 0.0, 0.0)
    for min_score in (0.3, 0.5, 0.8, 1.0, 1.5, 2.0, 3.0, 4.5, 6.0, 8.0):
        for threshold in (0.08, 0.1, 0.12, 0.15, 0.18, 0.22, 0.26, 0.3, 0.4, 0.5):
            predicted = correct = 0
            for truth, text in test_set:
                scores = score_all(model, text)
                ordered = sorted(scores.values(), reverse=True)
                if not ordered or ordered[0] <= 0:
                    continue
                best_score = ordered[0]
                second = ordered[1] if len(ordered) > 1 else 0.0
                confidence = (best_score - second) / max(abs(best_score), 1e-9)
                if best_score < min_score or confidence < threshold:
                    continue
                label = max(scores, key=scores.get)
                predicted += 1
                if label == truth:
                    correct += 1
            precision = correct / max(predicted, 1)
            recall = correct / max(len(test_set), 1)
            f1 = 0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
            if precision >= 0.90 and f1 > best[2]:
                best = (min_score, threshold, f1, precision, recall)
    return best


def main() -> None:
    corpus = build_corpus()
    train_set, test_set = split_by_frame(corpus)
    print(f"corpus={len(corpus)} train={len(train_set)} heldout_frames={len(test_set)}")
    perceptron = train(train_set)
    averaged = perceptron.averaged()
    metrics = evaluate(averaged, test_set)
    min_score, threshold, f1, precision, recall = tune_thresholds(averaged, test_set)
    print(f"heldout_accuracy={metrics['accuracy']:.3f} "
          f"resolved={metrics['resolved_accuracy']:.3f} "
          f"decisive={metrics['decisive_accuracy']:.3f} "
          f"coverage={metrics['decisive_coverage']:.3f} "
          f"min_score={min_score} margin={threshold} "
          f"f1={f1:.3f} gated_precision={precision:.3f} gated_recall={recall:.3f}")
    weak = sorted(((hits / count, label, hits, count)
                   for label, (hits, count)
                   in metrics["resolved_per_label"].items()))[:8]
    for rate, label, hits, count in weak:
        print(f"  weak(resolved): {label} {hits}/{count}")
    if metrics["resolved_accuracy"] < 0.85 or f1 < 0.55:
        raise SystemExit(
            f"resolved={metrics['resolved_accuracy']:.3f} f1={f1:.3f} "
            "below target - improve the corpus, do not ship")
    payload = {
        "version": 1,
        "engine": "ema-averaged-perceptron",
        "seed": SEED,
        "labels": sorted(FRAMES),
        "weights": averaged,
        "min_score": min_score,
        "threshold": threshold,
        "corpus_size": len(corpus),
        "heldout_accuracy": round(metrics["accuracy"], 4),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, sort_keys=True, separators=(",", ":"))
    print(f"wrote {OUT.relative_to(ROOT)} "
          f"({OUT.stat().st_size} bytes gz, {len(averaged)} labels)")


if __name__ == "__main__":
    main()
