"""Intent classification and entity extraction for patient messages.

A weighted keyword classifier with fuzzy matching for spelling mistakes ("apointment",
"perscription"). It is deterministic, fast, needs no model, and every decision can be explained
by the keywords it matched. ``confidence`` is in [0, 1]; below ``CONFIDENCE_THRESHOLD`` the
receptionist asks a clarifying question instead of guessing.

Safety levels (emergency, urgent) are not decided here: ``safety.check`` runs first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import get_close_matches

from app.reception.safety import normalise

CONFIDENCE_THRESHOLD = 0.5

INTENTS = (
    "book_appointment",
    "cancel_appointment",
    "reschedule_appointment",
    "appointment_status",
    "opening_hours",
    "practice_info",
    "prescription",
    "test_results",
    "referral",
    "admin",
    "general_info",
    "human",
    "greeting",
    "unknown",
)

# Information intents are answered from the approved documents with citations.
INFORMATION_INTENTS = frozenset(
    {
        "opening_hours",
        "practice_info",
        "prescription",
        "test_results",
        "referral",
        "admin",
        "general_info",
    }
)

# phrase -> weight. Multi-word phrases are matched as substrings of the normalised text;
# single words are matched per token, with fuzzy matching for words of 6+ letters.
_KEYWORDS: dict[str, dict[str, float]] = {
    "book_appointment": {
        "book": 1.5,
        "appt": 2.5,
        "appts": 2.5,
        "booking": 1.0,
        "appointment": 1.0,
        "see a doctor": 2.0,
        "see the doctor": 2.0,
        "see a gp": 2.0,
        "see the nurse": 2.0,
        "see a nurse": 2.0,
        "make an appointment": 2.5,
        "need an appointment": 2.5,
        "want an appointment": 2.5,
        "get an appointment": 2.5,
        "available": 0.5,
        "slot": 1.0,
        "blood test": 1.0,
        "अपॉइंटमेंट": 1.0,
        "बुक": 1.5,
        "అపాయింట్‌మెంట్": 1.0,
        "అపాయింట్మెంట్": 1.0,
        "బుక్": 1.5,
    },
    "cancel_appointment": {
        "cancel": 3.0,
        "cancellation": 3.0,
        "can't make it": 2.5,
        "cannot make it": 2.5,
        "won't be able to come": 2.5,
        "रद्द": 3.0,
        "रद": 2.0,
        "రద్దు": 3.0,
    },
    "reschedule_appointment": {
        "reschedule": 3.0,
        "rebook": 3.0,
        "move my appointment": 3.0,
        "change my appointment": 3.0,
        "different time": 2.0,
        "different day": 2.0,
        "another time": 2.0,
        "another day": 1.5,
        "postpone": 3.0,
        "बदल": 2.0,
        "మార్చ": 2.0,
    },
    "appointment_status": {
        "status": 2.0,
        "my appointments": 2.0,
        "my booking": 2.0,
        "is my appointment": 2.0,
        "confirmed": 1.5,
        "approved": 1.5,
        "when is my": 2.0,
    },
    "opening_hours": {
        "open": 2.0,
        "opening": 2.0,
        "hours": 1.5,
        "close": 1.5,
        "closing": 2.0,
        "closed": 1.5,
        "what time": 1.0,
        "weekend": 1.0,
        "saturday": 1.0,
        "sunday": 1.0,
        "bank holiday": 1.5,
        "खुला": 2.0,
        "समय": 1.0,
        "తెరిచి": 2.0,
        "సమయం": 1.0,
    },
    "practice_info": {
        "address": 2.0,
        "where are you": 2.0,
        "parking": 2.0,
        "phone number": 2.0,
        "contact": 1.5,
        "email": 1.0,
        "register": 2.0,
        "registration": 2.0,
        "new patient": 2.0,
        "wheelchair": 1.5,
        "interpreter": 1.5,
        "services": 1.0,
        "clinic": 0.5,
    },
    "prescription": {
        "prescription": 3.0,
        "repeat": 1.5,
        "medication": 1.0,
        "medicine": 1.0,
        "refill": 2.5,
        "pharmacy": 1.5,
        "inhaler": 1.0,
        "दवा": 1.5,
        "पर्ची": 2.0,
        "మందు": 1.5,
        "ప్రిస్క్రిప్షన్": 3.0,
    },
    "test_results": {
        "result": 2.5,
        "results": 2.5,
        "blood results": 3.0,
        "test came back": 3.0,
        "x-ray": 1.0,
        "scan": 1.0,
        "रिपोर्ट": 2.5,
        "रिजल्ट": 2.5,
        "రిపోర్ట్": 2.5,
        "ఫలితాలు": 2.5,
    },
    "referral": {
        "referral": 3.0,
        "refer": 2.5,
        "referred": 2.5,
        "specialist": 1.5,
        "hospital letter": 2.0,
        "consultant": 1.5,
    },
    "admin": {
        "fit note": 3.0,
        "sick note": 3.0,
        "letter": 1.5,
        "form": 1.0,
        "medical records": 2.5,
        "change my address": 3.0,
        "update my details": 3.0,
        "phone number change": 2.5,
        "complaint": 2.5,
        "feedback": 1.5,
        "nhs app": 2.0,
    },
    "general_info": {
        "flu jab": 2.5,
        "vaccination": 2.0,
        "vaccine": 2.0,
        "travel": 1.0,
        "smear": 2.0,
        "health check": 2.0,
        "information": 0.5,
        "how do i": 0.5,
        "nhs": 0.3,
    },
    "human": {
        "human": 3.0,
        "real person": 3.0,
        "receptionist": 3.0,
        "speak to someone": 3.0,
        "talk to someone": 3.0,
        "call me": 2.0,
        "call back": 2.0,
        "callback": 2.0,
        "staff": 1.5,
        "agent": 1.5,
        "इंसान": 3.0,
        "व्यक्ति से बात": 3.0,
        "మనిషి": 3.0,
        "వ్యక్తితో మాట్లాడ": 3.0,
    },
    "greeting": {
        "hello": 2.5,
        "hi": 2.5,
        "hey": 2.5,
        "good morning": 2.5,
        "good afternoon": 2.5,
        "thanks": 2.5,
        "thank you": 2.5,
        "नमस्ते": 2.5,
        "నమస్తే": 2.5,
        "నమస్కారం": 2.5,
    },
}

_WORD = re.compile(r"[\w'\-]+", re.UNICODE)
_SINGLE: dict[str, list[tuple[str, str, float]]] = {}
for _intent, _kw in _KEYWORDS.items():
    for _phrase, _weight in _kw.items():
        if " " not in _phrase and _phrase.isascii():
            _SINGLE.setdefault(_phrase.lower(), []).append((_intent, _phrase, _weight))
_FUZZY_VOCAB = [w for w in _SINGLE if len(w) >= 6 and w.isascii()]


@dataclass
class Entities:
    date: str | None = None  # ISO date
    time: str | None = None  # HH:MM
    period: str | None = None  # morning / afternoon / evening
    department: str | None = None
    reference: str | None = None

    def as_dict(self) -> dict[str, str]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class IntentResult:
    intent: str
    confidence: float
    matched: list[str] = field(default_factory=list)
    entities: Entities = field(default_factory=Entities)
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def confident(self) -> bool:
        return self.confidence >= CONFIDENCE_THRESHOLD


def _tokens(text: str) -> list[str]:
    return [t.lower().strip("'-") for t in _WORD.findall(text)]


def classify(text: str, *, today: date | None = None) -> IntentResult:
    clean = normalise(text).lower()
    tokens = _tokens(clean)
    scores: dict[str, float] = {}
    matched: list[str] = []

    for intent, keywords in _KEYWORDS.items():
        for phrase, weight in keywords.items():
            # Phrases, and words in Hindi or Telugu script (which take suffixes), match as
            # substrings of the message.
            if (" " in phrase or not phrase.isascii()) and phrase.lower() in clean:
                scores[intent] = scores.get(intent, 0.0) + weight
                matched.append(phrase)
    for tok in tokens:
        hits = _SINGLE.get(tok)
        if hits is None and len(tok) >= 6 and tok.isascii():
            close = get_close_matches(tok, _FUZZY_VOCAB, n=1, cutoff=0.8)
            hits = _SINGLE.get(close[0]) if close else None
        for intent, phrase, weight in hits or []:
            scores[intent] = scores.get(intent, 0.0) + weight
            matched.append(phrase)

    # "cancel/reschedule my appointment" mentions "appointment": do not let booking win.
    for stronger in ("cancel_appointment", "reschedule_appointment", "appointment_status"):
        if scores.get(stronger, 0) >= 2.0 and "book_appointment" in scores:
            scores["book_appointment"] = max(0.0, scores["book_appointment"] - 1.0)

    entities = extract_entities(text, today=today)
    if not scores or max(scores.values()) <= 0:
        return IntentResult("unknown", 0.0, matched, entities, scores)

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_intent, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    strength = min(1.0, top / 2.5)
    margin = (top - second) / top
    confidence = round(strength * (0.5 + 0.5 * margin), 3)
    if top_intent == "greeting" and len(ranked) > 1 and second >= 1.0:
        # "hi, I need to cancel": the greeting is not the request.
        top_intent, top = ranked[1]
        confidence = round(min(1.0, top / 2.5) * 0.9, 3)
    elif len(ranked) > 1 and ranked[1][0] == "greeting":
        # A greeting next to a request does not make the request less clear.
        confidence = round(strength, 3)
    return IntentResult(top_intent, confidence, matched, entities, scores)


# --- entities -------------------------------------------------------------------------------

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}
_DEPARTMENTS = {
    "gp": ("gp", "doctor", "dr ", "डॉक्टर", "డాక్టర్"),
    "nurse": ("nurse", "नर्स", "నర్స్"),
    "blood_test": ("blood test", "phlebotom", "blood sample", "blood tests"),
    "pharmacist": ("pharmacist", "medication review"),
}
_REF = re.compile(r"\bAPT-?(\d{4,8})\b", re.IGNORECASE)
_TIME_12 = re.compile(r"\b(1[0-2]|0?[1-9])(?:[:.]([0-5]\d))?\s*(am|pm)\b", re.IGNORECASE)
_TIME_24 = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_DMY = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b")
_D_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]{3,9})\b", re.IGNORECASE)
_MONTH_D = re.compile(r"\b([a-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.IGNORECASE)


def _future(d: date, today: date) -> date:
    return d if d >= today else d.replace(year=d.year + 1)


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def extract_entities(text: str, *, today: date | None = None) -> Entities:
    today = today or date.today()
    low = normalise(text).lower()
    ent = Entities()

    m = _REF.search(text)
    if m:
        ent.reference = f"APT-{m.group(1)}"

    for dept, words in _DEPARTMENTS.items():
        if any(w in low for w in words):
            ent.department = dept
            break

    found: date | None = None
    if re.search(r"\btoday\b|आज|ఈరోజు|ఈ రోజు", low):
        found = today
    elif re.search(r"\btomorrow\b|कल|రేపు", low):
        found = today + timedelta(days=1)
    else:
        for i, name in enumerate(_WEEKDAYS):
            if re.search(rf"\b(?:next |this |on )?{name}\b", low):
                # "Monday" and "next Monday" both mean the coming Monday (never today).
                ahead = (i - today.weekday()) % 7 or 7
                found = today + timedelta(days=ahead)
                break
    if found is None:
        for rx, order in ((_D_MONTH, "dm"), (_MONTH_D, "md")):
            for mm in rx.finditer(low):
                day_s, mon_s = (
                    (mm.group(1), mm.group(2)) if order == "dm" else (mm.group(2), mm.group(1))
                )
                mon = _MONTHS.get(mon_s.lower())
                if mon:
                    d = _safe_date(today.year, mon, int(day_s))
                    if d:
                        found = _future(d, today)
                        break
            if found:
                break
    if found is None:
        dmy = _DMY.search(low)
        if dmy:
            day, mon = int(dmy.group(1)), int(dmy.group(2))  # UK order: day/month
            year = int(dmy.group(3)) if dmy.group(3) else today.year
            if year < 100:
                year += 2000
            d = _safe_date(year, mon, day)
            if d:
                found = d if dmy.group(3) else _future(d, today)
    if found is not None:
        ent.date = found.isoformat()

    t = _TIME_12.search(low)
    if t:
        hour = int(t.group(1)) % 12 + (12 if t.group(3).lower() == "pm" else 0)
        ent.time = f"{hour:02d}:{int(t.group(2) or 0):02d}"
    else:
        t2 = _TIME_24.search(low)
        if t2:
            ent.time = f"{int(t2.group(1)):02d}:{t2.group(2)}"
    for period in ("morning", "afternoon", "evening"):
        if period in low:
            ent.period = period
            break
    return ent
