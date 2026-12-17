"""A plain-language, bilingual (English / हिंदी) front for the GridShift chat bot.

The bot (backend/app/bots.py) understands commands such as `task add <JSON>` and shows ISO timestamps.
This layer lets a shop owner chat normally:
  - the first message asks for a language (two taps), and `language` / `भाषा` switches any time;
  - menus and choices arrive as tap-to-choose WhatsApp polls, and every answer ends with a few
    suggested next steps, so the person always knows what to do;
  - typed replies work too: numbers, English, Hinglish (bijli gayi, haan) or Devanagari (बिजली गई, १ घंटा);
  - answers like "45 min", "1.5 hours", "डेढ़ घंटा", "5 pm", "शाम 5 बजे", "kal 11 am" are understood.
All planning is still the bot's: this layer only builds the bot's own commands.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable

IST = timezone(timedelta(hours=5, minutes=30))
Bot = Callable[[str], dict]  # one bot command -> {"text": ...} or {"image": ..., "caption": ...}
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# ---- every message, in both languages ----------------------------------------------------------
S = {
    "en": {
        "choose_lang": "Hi! 👋 I'm *GridShift*. I plan your day's work around power cuts.\n\nWhich language do you prefer?",
        "lang_set": "Okay, I'll reply in English. You can change this any time by sending *language*.",
        "menu_title": "What would you like to do?",
        "menu_hint": "Tap an option below, or just type, like _plan my day_ or _power gone_.",
        "next": "What next?",
        "unknown": "Sorry, I didn't get that. Tap an option below, or type *menu*.",
        "cancelled": "Okay, stopped.",
        "thanks": "You're welcome! 🙏",
        "no_jobs_plan": "You don't have any jobs yet. Add one, or try the sample bakery day.",
        "no_plan": "You don't have a plan yet.",
        "demo": "Loaded a sample day for *Asha's home bakery*: dough, baking, packing and deliveries. Baking and charging need power; the rest doesn't.",
        "cut_ask": "Sorry about the power cut. 🔌\nHow long do you think it will last?",
        "cut_ask_opts": ["30 min", "1 hour", "2 hours", "Don't know"],
        "cut_bad": "Please tap a length, or type one like *1 hour* or *45 min*.",
        "cut_assumed": "I've assumed 2 hours. ",
        "cut_done": "{note}I've replanned your day around the cut (*{start}–{end}*). Work already done is kept.",
        "cut_none": "Noted. You don't have any jobs yet, so there's nothing to replan.",
        "later_ask": "When does the cut start? (for example *3 pm* or *tomorrow 10 am*)",
        "later_bad": "Please send a time like *3 pm* or *tomorrow 10 am*.",
        "later_len": "From {start} {day}. How long will it last?",
        "later_len_opts": ["1 hour", "2 hours", "3 hours", "4 hours"],
        "later_len_bad": "Please tap a length, or type one like *2 hours*.",
        "later_done": "Noted: a power cut is expected *{start}–{end} {day}*. I've planned power jobs around it.",
        "add_name": "What's the job? (for example *Bake bread* or *Stitch 5 blouses*)\nSend *cancel* to stop.",
        "add_name_bad": "Please send the job's name.",
        "add_minutes": "How long does *{name}* take?",
        "add_minutes_opts": ["15 min", "30 min", "1 hour", "2 hours"],
        "add_minutes_bad": "Please tap a length, or type one like *45 min* or *1.5 hours*.",
        "add_power": "Does it need electricity? (an oven, sewing machine or charger does)",
        "add_power_opts": ["Yes, needs power", "No power needed"],
        "yes_no_bad": "Please tap *yes* or *no*.",
        "add_due": "By when must it be done?",
        "add_due_opts": ["In 2 hours", "This evening (6 pm)", "Tomorrow 11 am", "No rush"],
        "add_due_bad": "Please tap a time, or type one like *5 pm* or *no rush*.",
        "add_done": "Added *{name}* ({length}{power}, due {due} {day}).",
        "add_fail": "I couldn't add that job: {reason}",
        "jobs_none": "No jobs yet.",
        "jobs_title": "*Your jobs* (⚡ needs power)",
        "jobs_line": "{i}. {title} — {length}{power}, due {due}",
        "remove_ask": "Which job should I remove?",
        "remove_none": "There are no jobs to remove.",
        "remove_bad": "Please tap a job, or type its number.",
        "removed": "Removed *{title}*.",
        "reset_ask": "This deletes all your jobs and your plan. Are you sure?",
        "reset_opts": ["Yes, delete everything", "No, keep it"],
        "reset_done": "Done, everything is deleted. Send *hi* to start again.",
        "reset_kept": "Okay, nothing was deleted.",
        "cuts_none": "You haven't told me about any power cuts.",
        "cuts_title": "*Power cuts*",
        "cut_line": "• {kind} {start}–{end} {day}",
        "kind_cut": "Power cut", "kind_expected": "Expected cut",
        "now_off": "🔌 Power is off until about *{end}*, so do jobs that don't need power.",
        "now_doing": "*Now:* {title} (until {end})",
        "now_next": "*Next:* {title} at {start}",
        "now_starts": "Your day starts at {start} with {title}.",
        "now_past": "Everything in this plan is done or its time has passed.",
        "now_empty": "Nothing is planned.",
        "back": "Good! 💡 Want me to replan now that the power is back?",
        "plan_title": "*Your plan* ({day})",
        "plan_title_empty": "*Your plan*",
        "plan_cut": "🔌 {start}–{end}  {kind}",
        "plan_done": "✅ Done: {items}",
        "plan_missing": "⚠️ Doesn't fit: {items}",
        "plan_nothing": "Nothing planned yet.",
        "plan_key": "(⚡ needs power)",
        "chart_caption": "Your plan. ⚡ marks jobs that need power.",
        "today": "today", "tomorrow": "tomorrow",
        "needs_power": ", needs power",
        "no_time": "no time left",
        "error": "Something went wrong there. Tap *Main menu* to start again.",
        "online_only": "That needs the online GridShift service, which this version doesn't use.",
        "more_title": "More options:",
    },
    "hi": {
        "choose_lang": "नमस्ते! 👋 मैं *GridShift* हूँ। मैं बिजली कटौती के हिसाब से आपके दिन का काम प्लान करता हूँ।\n\nआप कौन सी भाषा चाहेंगे?",
        "lang_set": "ठीक है, मैं हिंदी में जवाब दूँगा। भाषा बदलने के लिए कभी भी *भाषा* लिखें।",
        "menu_title": "आप क्या करना चाहेंगे?",
        "menu_hint": "नीचे कोई विकल्प चुनें, या लिखें, जैसे _दिन का प्लान_ या _बिजली गई_।",
        "next": "आगे क्या करें?",
        "unknown": "माफ़ कीजिए, मैं समझ नहीं पाया। नीचे कोई विकल्प चुनें, या *मेनू* लिखें।",
        "cancelled": "ठीक है, रोक दिया।",
        "thanks": "आपका स्वागत है! 🙏",
        "no_jobs_plan": "अभी कोई काम नहीं जोड़ा गया है। एक काम जोड़ें, या बेकरी वाला नमूना दिन आज़माएँ।",
        "no_plan": "अभी आपका कोई प्लान नहीं है।",
        "demo": "*आशा की घरेलू बेकरी* का एक नमूना दिन लोड हो गया: आटा, बेकिंग, पैकिंग और डिलीवरी। बेकिंग और चार्जिंग के लिए बिजली चाहिए, बाकी के लिए नहीं।",
        "cut_ask": "बिजली कटौती का अफ़सोस है। 🔌\nआपके हिसाब से यह कितनी देर चलेगी?",
        "cut_ask_opts": ["30 मिनट", "1 घंटा", "2 घंटे", "पता नहीं"],
        "cut_bad": "कृपया समय चुनें, या लिखें जैसे *1 घंटा* या *45 मिनट*।",
        "cut_assumed": "मैंने 2 घंटे मान लिए हैं। ",
        "cut_done": "{note}मैंने कटौती (*{start}–{end}*) के हिसाब से आपका दिन दोबारा प्लान कर दिया है। जो काम हो चुका है, वह सुरक्षित है।",
        "cut_none": "नोट कर लिया। अभी कोई काम नहीं है, इसलिए दोबारा प्लान करने को कुछ नहीं है।",
        "later_ask": "कटौती कब शुरू होगी? (जैसे *दोपहर 3 बजे* या *कल सुबह 10 बजे*)",
        "later_bad": "कृपया समय लिखें, जैसे *3 बजे* या *कल सुबह 10 बजे*।",
        "later_len": "{day} {start} से। यह कितनी देर चलेगी?",
        "later_len_opts": ["1 घंटा", "2 घंटे", "3 घंटे", "4 घंटे"],
        "later_len_bad": "कृपया समय चुनें, या लिखें जैसे *2 घंटे*।",
        "later_done": "नोट कर लिया: *{day} {start}–{end}* बिजली कटौती की उम्मीद है। मैंने बिजली वाले काम इसके हिसाब से रखे हैं।",
        "add_name": "कौन सा काम है? (जैसे *ब्रेड बेक करना* या *5 ब्लाउज़ सिलना*)\nरोकने के लिए *रद्द* लिखें।",
        "add_name_bad": "कृपया काम का नाम लिखें।",
        "add_minutes": "*{name}* में कितना समय लगता है?",
        "add_minutes_opts": ["15 मिनट", "30 मिनट", "1 घंटा", "2 घंटे"],
        "add_minutes_bad": "कृपया समय चुनें, या लिखें जैसे *45 मिनट* या *डेढ़ घंटा*।",
        "add_power": "क्या इसमें बिजली लगती है? (जैसे ओवन, सिलाई मशीन या चार्जर)",
        "add_power_opts": ["हाँ, बिजली चाहिए", "बिजली नहीं चाहिए"],
        "yes_no_bad": "कृपया *हाँ* या *नहीं* चुनें।",
        "add_due": "यह कब तक पूरा होना चाहिए?",
        "add_due_opts": ["2 घंटे में", "आज शाम (6 बजे)", "कल सुबह 11 बजे", "कोई जल्दी नहीं"],
        "add_due_bad": "कृपया समय चुनें, या लिखें जैसे *शाम 5 बजे* या *कोई जल्दी नहीं*।",
        "add_done": "*{name}* जोड़ दिया ({length}{power}, {day} {due} तक)।",
        "add_fail": "यह काम नहीं जुड़ पाया: {reason}",
        "jobs_none": "अभी कोई काम नहीं है।",
        "jobs_title": "*आपके काम* (⚡ = बिजली चाहिए)",
        "jobs_line": "{i}. {title} — {length}{power}, {due} तक",
        "remove_ask": "कौन सा काम हटाऊँ?",
        "remove_none": "हटाने के लिए कोई काम नहीं है।",
        "remove_bad": "कृपया कोई काम चुनें, या उसका नंबर लिखें।",
        "removed": "*{title}* हटा दिया।",
        "reset_ask": "इससे आपके सारे काम और प्लान मिट जाएँगे। क्या आप पक्का चाहते हैं?",
        "reset_opts": ["हाँ, सब मिटा दें", "नहीं, रहने दें"],
        "reset_done": "हो गया, सब मिटा दिया। दोबारा शुरू करने के लिए *नमस्ते* लिखें।",
        "reset_kept": "ठीक है, कुछ नहीं मिटाया।",
        "cuts_none": "आपने अभी किसी बिजली कटौती के बारे में नहीं बताया है।",
        "cuts_title": "*बिजली कटौती*",
        "cut_line": "• {kind} {day} {start}–{end}",
        "kind_cut": "बिजली कटौती", "kind_expected": "संभावित कटौती",
        "now_off": "🔌 बिजली लगभग *{end}* तक नहीं है, इसलिए बिना बिजली वाले काम करें।",
        "now_doing": "*अभी:* {title} ({end} तक)",
        "now_next": "*इसके बाद:* {title}, {start} पर",
        "now_starts": "आपका दिन {start} पर {title} से शुरू होगा।",
        "now_past": "इस प्लान के सारे काम हो चुके हैं या उनका समय निकल गया है।",
        "now_empty": "कुछ भी प्लान नहीं है।",
        "back": "बढ़िया! 💡 बिजली वापस आ गई है, तो क्या मैं दोबारा प्लान करूँ?",
        "plan_title": "*आपका प्लान* ({day})",
        "plan_title_empty": "*आपका प्लान*",
        "plan_cut": "🔌 {start}–{end}  {kind}",
        "plan_done": "✅ हो गया: {items}",
        "plan_missing": "⚠️ समय में नहीं आया: {items}",
        "plan_nothing": "अभी कुछ भी प्लान नहीं है।",
        "plan_key": "(⚡ = बिजली चाहिए)",
        "chart_caption": "आपका प्लान। ⚡ वाले कामों में बिजली लगती है।",
        "today": "आज", "tomorrow": "कल",
        "needs_power": ", बिजली चाहिए",
        "no_time": "समय नहीं बचा",
        "error": "कुछ गड़बड़ हो गई। दोबारा शुरू करने के लिए *मुख्य मेनू* चुनें।",
        "online_only": "इसके लिए ऑनलाइन GridShift सेवा चाहिए, जो यह संस्करण इस्तेमाल नहीं करता।",
        "more_title": "और विकल्प:",
    },
}

# Menu entries: (action, English label, Hindi label). Labels are also what a tapped poll option sends back.
MAIN = [
    ("plan", "📅 Plan my day", "📅 दिन का प्लान बनाएँ"),
    ("now", "👉 What should I do now?", "👉 अभी क्या करूँ?"),
    ("cut_now", "🔌 Power just went", "🔌 बिजली अभी गई"),
    ("cut_later", "⏰ A power cut is coming later", "⏰ बाद में कटौती होगी"),
    ("add", "➕ Add a job", "➕ काम जोड़ें"),
    ("jobs", "📋 See my jobs", "📋 मेरे काम देखें"),
    ("chart", "🖼️ See the plan as a picture", "🖼️ प्लान की तस्वीर"),
    ("demo", "🧁 Try a sample bakery day", "🧁 नमूना बेकरी दिन आज़माएँ"),
    ("more", "⚙️ More options", "⚙️ और विकल्प"),
    ("language", "🌐 Language / भाषा", "🌐 भाषा / Language"),
]
MORE = [
    ("remove", "🗑️ Remove a job", "🗑️ काम हटाएँ"),
    ("cuts", "🔌 Power cuts I told you about", "🔌 बताई गई कटौतियाँ"),
    ("back", "💡 Power is back", "💡 बिजली वापस आ गई"),
    ("simulate", "🧪 Test a power cut (no changes)", "🧪 कटौती आज़माएँ (बिना बदलाव)"),
    ("compare", "📊 Compare ways to plan", "📊 प्लान के तरीकों की तुलना"),
    ("reset", "♻️ Delete everything", "♻️ सब मिटाएँ"),
    ("menu", "🏠 Main menu", "🏠 मुख्य मेनू"),
]
EXTRA = [("menu", "🏠 Main menu", "🏠 मुख्य मेनू")]
LANG_OPTIONS = [("en", "English"), ("hi", "हिंदी (Hindi)")]
_ALL = MAIN + MORE + EXTRA
LABEL_TO_ACTION = {label.lower(): action for action, en, hi in _ALL for label in (en, hi)}
LABEL = {(action, lng): label for action, en, hi in _ALL for lng, label in (("en", en), ("hi", hi))}

# Typed words and phrases (English, Hinglish, Devanagari) -> action.
PHRASES = [
    (("hi", "hello", "hey", "hii", "namaste", "namaskar", "menu", "start", "options", "0", "नमस्ते", "नमस्कार", "मेनू", "हेलो", "हाय", "शुरू", "मुख्य मेनू"), "menu"),
    (("1", "plan", "plan my day", "make a plan", "plan the day", "optimize", "my day", "replan", "plan banao", "प्लान", "दिन का प्लान", "प्लान बनाओ", "प्लान बनाएँ", "योजना"), "plan"),
    (("2", "now", "what now", "what next", "next", "what should i do", "what should i do now", "kya karu", "ab kya", "ab kya karu", "अभी क्या करूँ", "अभी क्या करूं", "अब क्या", "अब क्या करूँ", "आगे क्या"), "now"),
    (("3", "power gone", "power went", "power cut", "power is gone", "no power", "light gone", "lights gone", "bijli gayi",
      "bijli chali gayi", "light chali gayi", "current gone", "light gayi", "bijli nahi hai", "outage", "बिजली गई",
      "बिजली चली गई", "लाइट गई", "लाइट चली गई", "बिजली नहीं है", "कटौती", "बिजली कटौती", "करंट गया"), "cut_now"),
    (("4", "cut later", "planned cut", "power cut later", "power cut coming", "cut coming", "scheduled cut", "बाद में कटौती", "कटौती होगी", "कटौती आएगी"), "cut_later"),
    (("5", "add", "add job", "add a job", "add task", "new job", "new task", "kaam jodo", "काम जोड़ें", "काम जोड़ो", "नया काम"), "add"),
    (("6", "jobs", "my jobs", "tasks", "list", "kaam", "मेरे काम", "काम देखें", "काम", "सूची"), "jobs"),
    (("7", "picture", "chart", "plan picture", "show plan", "image", "photo", "tasveer", "तस्वीर", "फोटो", "चार्ट"), "chart"),
    (("8", "demo", "sample", "try", "example", "नमूना", "डेमो"), "demo"),
    (("9", "more", "more options", "और", "और विकल्प"), "more"),
    (("10", "language", "lang", "bhasha", "english", "hindi", "भाषा", "हिंदी", "हिन्दी", "अंग्रेज़ी", "अंग्रेजी"), "language"),
    (("remove", "delete job", "remove job", "remove task", "हटाओ", "काम हटाएँ", "हटाएँ"), "remove"),
    (("what if", "simulate", "try a cut", "test a cut", "आज़माएँ"), "simulate"),
    (("compare", "evaluate", "तुलना"), "compare"),
    (("cuts", "outages", "power cuts", "कटौतियाँ"), "cuts"),
    (("reset", "start over", "delete everything", "सब मिटाएँ", "सब मिटाओ"), "reset"),
    (("power back", "power is back", "power came back", "bijli aa gayi", "light aa gayi", "current back", "बिजली आ गई", "लाइट आ गई", "बिजली वापस"), "back"),
    (("commands", "help", "मदद"), "commands"),
    (("cancel", "stop", "nevermind", "never mind", "radd", "रद्द", "रोको", "बंद"), "cancel"),
    (("thanks", "thank you", "ok", "okay", "great", "👍", "dhanyavad", "shukriya", "धन्यवाद", "शुक्रिया", "ठीक है"), "thanks"),
]


def _clean(text: str) -> str:
    t = text.translate(_DIGITS).lower()
    t = re.sub(r"[^\w\s'.:ऀ-ॿ]", " ", t)  # keep "." and ":" so "1.5 hours" and "5:30" survive
    t = re.sub(r"(?<!\d)[.:]|[.:](?!\d)", " ", t)  # but drop them when they are just punctuation
    return re.sub(r"\s+", " ", t).strip()


def match_action(text: str) -> str | None:
    """A tapped option, an exact phrase, or the longest phrase found in the message."""
    raw = text.strip().lower()
    if raw in LABEL_TO_ACTION:
        return LABEL_TO_ACTION[raw]
    clean = _clean(text)
    for words, action in PHRASES:
        if clean in words:
            return action
    best, best_len = None, 0
    for words, action in PHRASES:
        for w in words:
            if len(w) > 2 and not w.isdigit() and f" {w} " in f" {clean} " and len(w) > best_len:
                best, best_len = action, len(w)
    return best


# ---- parsing everyday answers (English, Hinglish, Hindi) ----------------------------------------

def parse_minutes(text: str) -> int | None:
    t = _clean(text)
    for word, value in [("डेढ़ घंटा", "90 min"), ("डेढ़ घंटे", "90 min"), ("ढाई घंटे", "150 min"), ("पौन घंटा", "45 min"),
                        ("सवा घंटा", "75 min"), ("आधा घंटा", "30 min"), ("आधे घंटे", "30 min"), ("half an hour", "30 min"),
                        ("half hour", "30 min"), ("an hour", "1 hour"), ("one hour", "1 hour"), ("एक घंटा", "1 hour"),
                        ("dedh ghanta", "90 min"), ("aadha ghanta", "30 min")]:
        t = t.replace(word, value)
    # End-of-word check that also works for Hindi: vowel signs like "ा" are not word characters for \b.
    end = r"(?![\wऀ-ॿ])"
    hours = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|ghanta|ghante|घंटा|घंटे|घंटों)" + end, t)
    mins = re.search(r"(\d+)\s*(m|min|mins|minute|minutes|minat|मिनट)" + end, t)
    if hours or mins:
        total = (float(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)
        return int(round(total)) or None
    bare = re.fullmatch(r"(\d+(?:\.\d+)?)", t)
    if bare:
        value = float(bare.group(1))
        return int(value * 60) if "." in bare.group(1) and value <= 12 else int(value)
    return None


def parse_clock(text: str, now: datetime) -> datetime | None:
    t = _clean(text)
    if (rel := re.search(r"(?:in|में)\s+(.+)|(.+)\s+(?:में|baad|बाद)$", t)) and (m := parse_minutes(rel.group(1) or rel.group(2))):
        return now + timedelta(minutes=m)
    if t in {"now", "abhi", "right now", "अभी"}:
        return now
    m = re.search(r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a m|p m)?", t)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    half = (m.group(3) or "").replace(" ", "")
    evening = any(w in t for w in ("शाम", "रात", "दोपहर", "evening", "night", "afternoon", "shaam", "raat", "dopahar"))
    morning = any(w in t for w in ("सुबह", "morning", "subah"))
    if (half == "pm" or evening) and hour < 12:
        hour += 12
    if (half == "am" or morning) and hour == 12:
        hour = 0
    if not half and not evening and not morning and hour < 7:  # "5" with no am/pm in a working day means 5 pm
        hour += 12
    if hour > 23 or minute > 59:
        return None
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if re.search(r"\b(tomorrow|kal)\b|कल", t):
        when += timedelta(days=1)
    elif when < now - timedelta(minutes=5):
        when += timedelta(days=1)
    return when


def yes_no(text: str) -> bool | None:
    t = _clean(text)
    if t.startswith(("yes", "y ", "haan", "han ", "ha ", "ji", "हाँ", "हां", "जी")) or t in {"y", "ha", "han", "sure", "yeah", "yep", "1"}:
        return True
    if t.startswith(("no", "nahi", "nahin", "nope", "नहीं", "नही", "ना ", "बिजली नहीं")) or t in {"n", "na", "ना", "2"}:
        return False
    return None


def _is_dont_know(text: str) -> bool:
    return bool(re.search(r"don'?t know|dont know|not sure|no idea|pata nahi|पता नहीं|मालूम नहीं|\?", text.lower()))


def _is_no_rush(text: str) -> bool:
    return bool(re.search(r"no rush|any ?time|whenever|skip|no deadline|koi jaldi nahi|कोई जल्दी नहीं|कभी भी", text.lower()))


# ---- readable output ----------------------------------------------------------------------------

def clock(value: str | datetime) -> str:
    when = (value if isinstance(value, datetime) else datetime.fromisoformat(value)).astimezone(IST)
    return when.strftime("%I:%M %p").lstrip("0").lower().replace(":00 ", " ")


_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})")


def humanize(text: str) -> str:
    """The bot's own replies, with readable times and without command jargon."""
    text = _ISO.sub(lambda m: clock(m.group(0).replace("Z", "+00:00")), text)
    for pattern in [r"\s*Use optimize to create a schedule\.", r"\s*Send optimize to (build a new|rebuild the) schedule\.",
                    r"\s*Use schedule to view it\.", r"\s*Send start or demo first\.",
                    r"\s*Send task add to create your first task, or demo to try a sample workflow\."]:
        text = re.sub(pattern, "", text)
    text = text.replace("Illustrative simulation only. No workspace changes were saved.",
                        "*What if the power went 75 minutes into the day?* (Just a test, your plan is unchanged.)")
    return text.replace(" | ", "\n").strip()


def duration(minutes: int, lang: str) -> str:
    h, m = divmod(minutes, 60)
    if lang == "hi":
        return (f"{h} घंटे" + (f" {m} मिनट" if m else "")) if h else f"{m} मिनट"
    return (f"{h}h" + (f" {m}m" if m else "")) if h else f"{m} min"


class Friendly:
    """Per-user conversation over the bot. `state` holds unfinished questions; `prefs` holds each user's language."""

    def __init__(self, bot_for: Callable[[str], Bot], workspace_for: Callable[[str], dict | None], state: dict,
                 prefs: dict | None = None, save_prefs: Callable[[dict], None] | None = None):
        self.bot_for, self.workspace_for, self.state = bot_for, workspace_for, state
        self.prefs = prefs if prefs is not None else {}
        self.save_prefs = save_prefs or (lambda _p: None)

    # ---- building replies ----
    def t(self, user: str, key: str, **kw) -> str:
        return S[self.lang(user)][key].format(**kw)

    def lang(self, user: str) -> str:
        return self.prefs.get(user, {}).get("lang", "en")

    def poll(self, user: str, name: str, actions: list[str]) -> dict:
        return {"poll": {"name": name, "options": [LABEL[(a, self.lang(user))] for a in actions]}}

    def choice(self, name: str, options: list[str]) -> dict:
        return {"poll": {"name": name, "options": options}}

    def menu(self, user: str, lead: str | None = None) -> list[dict]:
        text = (lead + "\n\n" if lead else "") + self.t(user, "menu_hint")
        return [{"text": text}, self.poll(user, self.t(user, "menu_title"), [a for a, *_ in MAIN])]

    def followed(self, user: str, text: str, actions: list[str]) -> list[dict]:
        """An answer followed by a few suggested next steps (always ending with the main menu)."""
        return [{"text": text}, self.poll(user, self.t(user, "next"), [*actions, "menu"])]

    # ---- entry point ----
    def handle(self, user: str, text: str, now: datetime | None = None) -> list[dict]:
        now = (now or datetime.now(IST)).astimezone(IST)
        bot = self.bot_for(user)
        prefs = self.prefs.setdefault(user, {})

        if "lang" not in prefs:  # first contact: two taps to choose a language, then the menu
            chosen = self._language_from(text, by_script=True)
            if chosen and _clean(text) in {"1", "2"} and not prefs.get("asked"):
                chosen = None
            if chosen is None or not prefs.get("asked"):
                prefs["asked"] = True
                self.save_prefs(self.prefs)
                if chosen is None:
                    return [self.choice(S["en"]["choose_lang"] + "\n\n" + S["hi"]["choose_lang"].split("\n\n")[-1],
                                        [label for _, label in LANG_OPTIONS])]
            return self._set_language(user, chosen or "en", bot)

        if DEVANAGARI.search(text) and self.lang(user) == "en":  # writing in Hindi switches replies to Hindi
            prefs["lang"] = "hi"
            self.save_prefs(self.prefs)

        if text.strip() in {label for _, label in LANG_OPTIONS}:
            self.state.pop(user, None)
            return self._set_language(user, self._language_from(text), bot)
        pending = self.state.get(user)
        action = match_action(text)
        if pending and pending.get("flow") == "language":
            chosen = self._language_from(text)
            self.state.pop(user, None)
            if chosen:
                return self._set_language(user, chosen, bot)
        if action == "cancel":
            self.state.pop(user, None)
            bot("cancel")
            return self.menu(user, self.t(user, "cancelled"))
        if pending and action not in {"menu", "more", "language", "commands"}:
            return self._continue(user, text, pending, bot, now)
        if pending:
            self.state.pop(user, None)

        if self.workspace_for(user) is None:
            bot("start")
        handler = getattr(self, f"_do_{action}", None) if action else None
        if handler:
            return handler(user, bot, now)
        if self._looks_like_bot_command(text):
            return self.followed(user, humanize(bot(text).get("text", "")), [])
        return self.menu(user, self.t(user, "unknown"))

    @staticmethod
    def _language_from(text: str, by_script: bool = False) -> str | None:
        """An explicit language answer ("English", "हिंदी", a tapped option, or 1/2 after the question).
        With by_script, a first message written in Devanagari also counts as choosing Hindi."""
        raw, t = text.strip(), _clean(text)
        for code, label in LANG_OPTIONS:
            if raw == label:
                return code
        if t in {"english", "1", "eng", "अंग्रेज़ी", "अंग्रेजी", "angrezi"}:
            return "en"
        if t in {"2", "hindi", "हिंदी", "हिन्दी", "हिंदी hindi"}:
            return "hi"
        return "hi" if by_script and DEVANAGARI.search(text) else None

    def _set_language(self, user, lang, bot):
        self.prefs.setdefault(user, {})["lang"] = lang
        self.save_prefs(self.prefs)
        if self.workspace_for(user) is None:
            bot("start")
        return self.menu(user, self.t(user, "lang_set"))

    @staticmethod
    def _looks_like_bot_command(text: str) -> bool:
        first = text.strip().split(maxsplit=1)[0].lower().lstrip("/") if text.strip() else ""
        return first in {"task", "outage", "horizon", "schedule", "workspace", "overview", "data", "export", "import",
                         "delete", "confirm", "link", "pending", "evaluate", "simulate", "tasks", "optimize"}

    # ---- one-step actions ----
    def _do_menu(self, user, bot, now):
        return self.menu(user)

    def _do_more(self, user, bot, now):
        return [self.poll(user, self.t(user, "more_title"), [a for a, *_ in MORE])]

    def _do_language(self, user, bot, now):
        self.state[user] = {"flow": "language"}
        return [self.choice("Language / भाषा", [label for _, label in LANG_OPTIONS])]

    def _do_commands(self, user, bot, now):
        return self.followed(user, humanize(bot("help").get("text", "")), [])

    def _do_thanks(self, user, bot, now):
        return self.followed(user, self.t(user, "thanks"), ["now", "plan"])

    def _do_demo(self, user, bot, now):
        bot("start")
        reply = bot("demo").get("text", "")
        if "loaded" not in reply.lower():
            return self.followed(user, humanize(reply), ["plan"])
        self._fit_day(user, bot, now, now + timedelta(hours=10))
        bot("optimize")
        return self.followed(user, self.t(user, "demo") + "\n\n" + self._plan_text(user, now), ["now", "cut_now", "chart"])

    def _do_plan(self, user, bot, now):
        tasks = (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", [])
        if not tasks:
            return self.followed(user, self.t(user, "no_jobs_plan"), ["add", "demo"])
        self._fit_day(user, bot, now, max(datetime.fromisoformat(t["deadline"]) for t in tasks))  # plan from now
        reply = bot("optimize").get("text", "")
        if "ready" not in reply.lower():
            return self.followed(user, humanize(reply), ["jobs"])
        return self.followed(user, self._plan_text(user, now), ["now", "cut_now", "chart"])

    def _do_now(self, user, bot, now):
        workspace = self.workspace_for(user) or {}
        schedule = workspace.get("schedule")
        if not schedule:
            return self.followed(user, self.t(user, "no_plan"), ["plan", "add"])
        titles = {t["id"]: t["title"] for t in workspace["workflow"].get("tasks", [])}
        placed = sorted((p for p in schedule["placements"] if p.get("status") == "scheduled" and p["end"] > p["start"]),
                        key=lambda p: p["start"])
        current = [p for p in placed if datetime.fromisoformat(p["start"]) <= now < datetime.fromisoformat(p["end"])]
        upcoming = [p for p in placed if datetime.fromisoformat(p["start"]) > now]
        cut = next((o for o in workspace["workflow"].get("outages", []) if o.get("status") == "confirmed"
                    and datetime.fromisoformat(o["start"]) <= now < datetime.fromisoformat(o["end"])), None)
        lines = [self.t(user, "now_off", end=clock(cut["end"]))] if cut else []
        lines += [self.t(user, "now_doing", title=titles.get(p["task_id"], p["task_id"]), end=clock(p["end"])) for p in current]
        if upcoming:
            lines.append(self.t(user, "now_next", title=titles.get(upcoming[0]["task_id"], ""), start=clock(upcoming[0]["start"])))
        if not lines:
            if placed:
                lines.append(self.t(user, "now_past"))
            else:
                lines.append(self.t(user, "now_empty"))
        return self.followed(user, "\n".join(lines), ["plan", "cut_now"] if not cut else ["back", "plan"])

    def _do_chart(self, user, bot, now):
        if not (self.workspace_for(user) or {}).get("schedule"):
            if not (self.workspace_for(user) or {}).get("workflow", {}).get("tasks"):
                return self.followed(user, self.t(user, "no_jobs_plan"), ["add", "demo"])
            bot("optimize")
        reply = bot("schedule chart")
        if reply.get("image"):
            return [{"image": reply["image"], "caption": self.t(user, "chart_caption")}, self.poll(user, self.t(user, "next"), ["now", "cut_now", "menu"])]
        return self.followed(user, humanize(reply.get("text", "")), ["plan"])

    def _do_jobs(self, user, bot, now):
        tasks = (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", [])
        if not tasks:
            return self.followed(user, self.t(user, "jobs_none"), ["add", "demo"])
        lang = self.lang(user)
        lines = [self.t(user, "jobs_line", i=i, title=t["title"], length=duration(t["duration_minutes"], lang),
                        power=" ⚡" if t.get("requires_electricity") else "", due=clock(t["deadline"])) for i, t in enumerate(tasks, 1)]
        return self.followed(user, self.t(user, "jobs_title") + "\n" + "\n".join(lines), ["add", "remove", "plan"])

    def _do_cuts(self, user, bot, now):
        outages = [o for o in (self.workspace_for(user) or {}).get("workflow", {}).get("outages", []) if o.get("status") != "historical"]
        if not outages:
            return self.followed(user, self.t(user, "cuts_none"), ["cut_now", "cut_later"])
        lines = [self.t(user, "cut_line", kind=self.t(user, "kind_cut" if o["status"] == "confirmed" else "kind_expected"),
                        start=clock(o["start"]), end=clock(o["end"]), day=self._day(user, o["start"], now)) for o in outages]
        return self.followed(user, self.t(user, "cuts_title") + "\n" + "\n".join(lines), ["cut_now", "plan"])

    def _do_simulate(self, user, bot, now):
        return self.followed(user, humanize(bot("simulate").get("text", "")), ["cut_now", "plan"])

    def _do_compare(self, user, bot, now):
        return self.followed(user, humanize(bot("evaluate").get("text", "")), ["plan"])

    def _do_back(self, user, bot, now):
        return self.followed(user, self.t(user, "back"), ["plan", "now"])

    # ---- guided actions ----
    def _do_cut_now(self, user, bot, now):
        if not (self.workspace_for(user) or {}).get("workflow", {}).get("tasks"):
            return self.followed(user, self.t(user, "cut_none"), ["add", "demo"])
        self.state[user] = {"flow": "cut_now"}
        return [self.choice(self.t(user, "cut_ask"), S[self.lang(user)]["cut_ask_opts"])]

    def _do_cut_later(self, user, bot, now):
        self.state[user] = {"flow": "cut_later", "step": "start"}
        return [{"text": self.t(user, "later_ask")}]

    def _do_add(self, user, bot, now):
        self.state[user] = {"flow": "add", "step": "name"}
        return [{"text": self.t(user, "add_name")}]

    def _do_remove(self, user, bot, now):
        tasks = (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", [])
        if not tasks:
            return self.followed(user, self.t(user, "remove_none"), ["add"])
        self.state[user] = {"flow": "remove"}
        return [self.choice(self.t(user, "remove_ask"), [f"{i}. {t['title']}"[:100] for i, t in enumerate(tasks[:12], 1)])]

    def _do_reset(self, user, bot, now):
        self.state[user] = {"flow": "reset"}
        return [self.choice(self.t(user, "reset_ask"), S[self.lang(user)]["reset_opts"])]

    def _continue(self, user, text, pending, bot, now):
        flow = pending["flow"]
        opts = S[self.lang(user)]
        if flow == "cut_now":
            dont_know = _is_dont_know(text) or text.strip() == opts["cut_ask_opts"][-1]
            minutes = 120 if dont_know else parse_minutes(text)
            if not minutes or minutes < 5 or minutes > 12 * 60:
                return [self.choice(self.t(user, "cut_bad"), opts["cut_ask_opts"])]
            self.state.pop(user, None)
            start = now.replace(second=0, microsecond=0)
            return self._add_outage(user, bot, now, start, start + timedelta(minutes=minutes), "confirmed",
                                    note=self.t(user, "cut_assumed") if dont_know else "")
        if flow == "cut_later":
            if pending["step"] == "start":
                when = parse_clock(text, now)
                if not when:
                    return [{"text": self.t(user, "later_bad")}]
                pending.update(step="length", start=when.isoformat())
                return [self.choice(self.t(user, "later_len", start=clock(when), day=self._day(user, when, now)), opts["later_len_opts"])]
            minutes = parse_minutes(text)
            if not minutes or minutes < 5 or minutes > 12 * 60:
                return [self.choice(self.t(user, "later_len_bad"), opts["later_len_opts"])]
            self.state.pop(user, None)
            start = datetime.fromisoformat(pending["start"])
            return self._add_outage(user, bot, now, start, start + timedelta(minutes=minutes), "planned")
        if flow == "add":
            return self._continue_add(user, text, pending, bot, now)
        if flow == "remove":
            tasks = (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", [])
            number = re.match(r"\s*(\d+)", _clean(text))
            if not number or not 1 <= int(number.group(1)) <= len(tasks):
                return [self.choice(self.t(user, "remove_bad"), [f"{i}. {t['title']}"[:100] for i, t in enumerate(tasks[:12], 1)])]
            self.state.pop(user, None)
            task = tasks[int(number.group(1)) - 1]
            reply = bot(f"task remove {task['id']}").get("text", "")
            text_out = self.t(user, "removed", title=task["title"]) if "removed" in reply.lower() else humanize(reply)
            return self.followed(user, text_out, ["plan", "jobs"])
        if flow == "reset":
            self.state.pop(user, None)
            answer = yes_no(text) if text.strip() not in opts["reset_opts"] else text.strip() == opts["reset_opts"][0]
            if answer:
                bot("delete workspace")
                bot("confirm delete")
                return [{"text": self.t(user, "reset_done")}]
            return self.menu(user, self.t(user, "reset_kept"))
        self.state.pop(user, None)
        return self.menu(user)

    def _continue_add(self, user, text, pending, bot, now):
        step, opts, lang = pending["step"], S[self.lang(user)], self.lang(user)
        if step == "name":
            name = text.strip()[:80]
            if len(name) < 2:
                return [{"text": self.t(user, "add_name_bad")}]
            pending.update(step="minutes", title=name)
            return [self.choice(self.t(user, "add_minutes", name=name), opts["add_minutes_opts"])]
        if step == "minutes":
            minutes = parse_minutes(text)
            if not minutes or minutes > 24 * 60:
                return [self.choice(self.t(user, "add_minutes_bad"), opts["add_minutes_opts"])]
            pending.update(step="power", minutes=minutes)
            return [self.choice(self.t(user, "add_power"), opts["add_power_opts"])]
        if step == "power":
            power_opts = opts["add_power_opts"]
            answer = (text.strip() == power_opts[0]) if text.strip() in power_opts else yes_no(text)
            if answer is None:
                return [self.choice(self.t(user, "yes_no_bad"), power_opts)]
            pending.update(step="due", power=answer)
            return [self.choice(self.t(user, "add_due"), opts["add_due_opts"])]
        if step == "due":
            due_opts = opts["add_due_opts"]
            if text.strip() == due_opts[0]:
                due = now + timedelta(hours=2)
            elif text.strip() == due_opts[1]:
                due = parse_clock("6 pm", now)
            elif text.strip() == due_opts[2]:
                due = (now + timedelta(days=1)).replace(hour=11, minute=0, second=0, microsecond=0)
            elif _is_no_rush(text) or text.strip() == due_opts[3]:
                due = now.replace(hour=21, minute=0, second=0, microsecond=0)
                if due <= now:
                    due += timedelta(days=1)
            else:
                due = parse_clock(text, now)
            if not due:
                return [self.choice(self.t(user, "add_due_bad"), due_opts)]
            self.state.pop(user, None)
            minutes = pending["minutes"]
            # A small shop usually has one person: give the job to whoever does the other jobs, so two of
            # your jobs aren't planned at the same time.
            people = [r for t in (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", []) for r in t.get("resources", [])]
            worker = max(set(people), key=people.count) if people else "Me"
            task = {"id": f"job-{secrets.token_hex(3)}", "title": pending["title"], "duration_minutes": minutes,
                    "dependencies": [], "deadline": due.isoformat(), "priority": 3, "resources": [worker],
                    "requires_electricity": pending["power"], "checkpoint_minutes": max(5, min(30, minutes)),
                    "completed_minutes": 0}
            self._fit_day(user, bot, now, due)
            reply = bot("task add " + json.dumps(task)).get("text", "")
            if "added" not in reply.lower():
                return self.followed(user, self.t(user, "add_fail", reason=humanize(reply)), ["add"])
            done = self.t(user, "add_done", name=task["title"], length=duration(minutes, lang),
                          power=self.t(user, "needs_power") if task["requires_electricity"] else "",
                          due=clock(due), day=self._day(user, due, now))
            return self.followed(user, done, ["add", "plan"])
        return self.menu(user)

    # ---- helpers ----
    def _day(self, user, value, now) -> str:
        when = (value if isinstance(value, datetime) else datetime.fromisoformat(value)).astimezone(IST)
        if when.date() == now.date():
            return self.t(user, "today")
        if when.date() == (now + timedelta(days=1)).date():
            return self.t(user, "tomorrow")
        return when.strftime("%d %b")

    def _fit_day(self, user, bot, now, until: datetime):
        """Make the planning window start now and reach the latest deadline, so plans never start in the past."""
        workflow = (self.workspace_for(user) or {}).get("workflow", {})
        deadlines = [datetime.fromisoformat(t["deadline"]) for t in workflow.get("tasks", [])] + [until]
        start = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
        hours = max(4, min(72, int((max(deadlines) - start).total_seconds() // 3600) + 2))
        current = workflow.get("horizon_start")
        if not current or datetime.fromisoformat(current) < start - timedelta(hours=1) or workflow.get("horizon_hours", 0) < hours:
            bot(f"horizon {start.isoformat()} {hours}")

    def _add_outage(self, user, bot, now, start, end, status, note=""):
        outage = {"id": f"cut-{secrets.token_hex(3)}", "start": start.isoformat(), "end": end.isoformat(),
                  "status": status, "scope": "My shop", "source": "WhatsApp chat"}
        self._fit_day(user, bot, now, end)
        if status == "confirmed" and not (self.workspace_for(user) or {}).get("schedule"):
            bot("optimize")
        reply = bot("outage add " + json.dumps(outage)).get("text", "")
        if "saved" not in reply.lower():
            return self.followed(user, humanize(reply), ["menu"])
        if status == "planned":
            bot("optimize")
            head = self.t(user, "later_done", start=clock(start), end=clock(end), day=self._day(user, start, now))
            return self.followed(user, head + "\n\n" + self._plan_text(user, now), ["now", "chart"])
        head = self.t(user, "cut_done", note=note, start=clock(start), end=clock(end))
        return self.followed(user, head + "\n\n" + self._plan_text(user, now), ["now", "back", "chart"])

    def _plan_text(self, user, now) -> str:
        workspace = self.workspace_for(user) or {}
        schedule = workspace.get("schedule") or {}
        tasks = {t["id"]: t for t in workspace.get("workflow", {}).get("tasks", [])}
        placed = sorted((p for p in schedule.get("placements", []) if p.get("status") == "scheduled" and p["end"] > p["start"]),
                        key=lambda p: p["start"])
        lines = [self.t(user, "plan_title", day=self._day(user, placed[0]["start"], now)) if placed else self.t(user, "plan_title_empty")]
        cuts = [o for o in workspace.get("workflow", {}).get("outages", []) if o.get("status") in {"confirmed", "planned"}]
        events = [(p["start"], f"{clock(p['start'])}–{clock(p['end'])}  {tasks.get(p['task_id'], {}).get('title', p['task_id'])}"
                   f"{' ⚡' if tasks.get(p['task_id'], {}).get('requires_electricity') else ''}") for p in placed]
        events += [(o["start"], self.t(user, "plan_cut", start=clock(o["start"]), end=clock(o["end"]),
                                       kind=self.t(user, "kind_cut" if o["status"] == "confirmed" else "kind_expected"))) for o in cuts]
        lines += [line for _, line in sorted(events)]
        done = [tasks[p["task_id"]]["title"] for p in schedule.get("placements", []) if p.get("reason") == "Completed" and p["task_id"] in tasks]
        if done:
            lines.append(self.t(user, "plan_done", items=", ".join(done)))
        missing = [f"{tasks.get(p['task_id'], {}).get('title', p['task_id'])} ({p.get('reason') or self.t(user, 'no_time')})"
                   for p in schedule.get("placements", []) if p.get("status") == "unscheduled"]
        if missing:
            lines.append(self.t(user, "plan_missing", items="; ".join(missing)))
        if len(lines) == 1:
            lines.append(self.t(user, "plan_nothing"))
        return "\n".join(lines) + "\n" + self.t(user, "plan_key")
