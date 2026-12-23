"""Healthcare safety rules. They run before intent detection and before any model call.

The rules are keyword and pattern based on purpose: they are predictable, testable and cannot
be talked out of their answer by a prompt. They err on the side of caution: a false alarm costs
one extra sentence, a missed emergency could cost a life. Replies are fixed text per language,
so a model can never change or delay emergency guidance (docs/HEALTHCARE_SAFETY.md).

Limits, stated plainly: keyword rules miss phrasings they do not know, and Hindi and Telugu
coverage is smaller than English. Anything the rules do not recognise still never reaches a
model as a request for clinical advice, because the receptionist has no clinical intents.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

Level = Literal["emergency", "self_harm", "urgent", "clinical_advice", "ok"]

# Ordered from most to least serious; the first level that matches wins.
_PATTERNS: dict[str, list[str]] = {
    "self_harm": [
        r"\bsuicid\w*",
        r"\bkill(?:ing)? my ?self\b",
        r"\bend(?:ing)? (?:my life|it all|things)\b",
        r"\btake my (?:own )?life\b",
        r"\bself[- ]?harm\w*",
        r"\b(?:harm|hurt|cut)(?:ing|ting)? my ?self\b",
        r"\b(?:want|wanted|going) to die\b",
        r"\bno (?:reason|point) (?:to|in) (?:live|living)\b",
        r"\boverdos\w*",
        # Hindi
        r"आत्महत्या",
        r"मरना चाहत",
        r"खुद को (?:नुकसान|चोट)",
        r"\b(?:aatmhatya|atmahatya|aatmahatya)\b",
        r"\bmarna chaht[aie]\b",
        # Telugu
        r"ఆత్మహత్య",
        r"చనిపోవాల",
        r"\bchanipovala\w*",
    ],
    "emergency": [
        r"\bchest (?:pain|pains|tightness|pressure)\b",
        r"\bpain in (?:my|his|her|their) chest\b",
        r"\bclutching (?:my|his|her|their) chest\b",
        r"\b(?:can'?t|cannot|couldn'?t) (?:catch|get) (?:my|his|her|their) breath\b",
        r"\bstrugg?l\w* (?:to )?breath\w*",
        r"\b(?:hard|difficult) to breathe?\b",
        r"\b(?:can ?not|can'?t|cannot|unable to|struggling to|difficulty|trouble) breath\w*",
        r"\bnot breathing\b",
        r"\bshort(?:ness)? of breath\b",
        r"\b(?:unconscious|unresponsive|passed out|collapsed|fainted and)\b",
        r"\b(?:stroke|face (?:is )?droop\w*|slurred speech)\b",
        r"\bheart attack\b",
        r"\b(?:seizure|fitting|having a fit|convulsion\w*)\b",
        r"\b(?:severe|heavy|uncontrolled|won'?t stop) bleeding\b",
        r"\bbleeding (?:heavily|a lot|won'?t stop)\b",
        r"\b(?:anaphyla\w*|throat (?:is )?(?:swelling|closing)|swollen (?:tongue|throat))\b",
        r"\b(?:choking|turning blue|blue lips)\b",
        r"\bsevere (?:allergic reaction|burn\w*|head injury)\b",
        # Hindi
        r"सीने में दर्द",
        r"छाती में दर्द",
        r"सा[ँं]स (?:नहीं|लेने में (?:तकलीफ|दिक्कत))",
        r"बेहोश",
        r"\b(?:seene|sine|chhati) (?:me|mein) dard\b",
        r"\bsaans? (?:nahi|nahin|lene me)\b",
        r"\bbehosh\b",
        # Telugu
        r"ఛాతీ ?(?:లో )?నొప్పి",
        r"ఊపిరి (?:ఆడ|తీసుకో)",
        r"స్పృహ (?:లేదు|తప్ప)",
        r"\b(?:chathi|chaati|chati) ?(?:lo )?noppi\b",
        r"\b(?:oopiri|upiri) (?:aadatledu|aadatam ledu|adatledu)\b",
    ],
    "urgent": [
        r"\burgent(?:ly)?\b",
        r"\b(?:getting|got) (?:much )?worse\b",
        r"\bhigh (?:fever|temperature)\b",
        r"\b(?:can'?t|cannot) (?:wait|keep (?:anything|fluids) down)\b",
        r"\bvomiting blood\b",
        r"\bsevere pain\b",
        r"\bneed (?:a )?doctor (?:today|now|right now)\b",
        r"तेज़? बुखार",
        r"\btez bukhar\b",
        r"ఎక్కువ జ్వరం",
        r"\b(?:ekkuva|chala) jwaram\b",
    ],
    "clinical_advice": [
        r"\bwhat (?:dose|dosage)\b",
        r"\bis it (?:ok|okay|safe|alright) to (?:take|mix|have)\b",
        r"\b(?:take|have) \d+ ?mg\b",
        r"\bhow (?:much|many) (?:\w+ )?(?:mg|tablets?|pills?|capsules?)\b",
        r"\b(?:dose|dosage) of\b",
        r"\bhow (?:much|many) (?:paracetamol|ibuprofen|aspirin|codeine|antibiotics?)\b",
        r"\b(?:should|can|could) i (?:take|have) (?:more |another |extra |some )?(?:\w+ )?"
        r"(?:mg|tablets?|pills?|paracetamol|ibuprofen|aspirin|codeine|antibiotics?|medicine|"
        r"medication|dose)\b",
        r"\bwhat (?:medicine|medication|tablet|drug)s? (?:should|can|do) i\b",
        r"\b(?:do|might|could) i have (?:a |an )?(?:cancer|diabetes|covid|flu|infection|virus|"
        r"tumou?r|\w+itis|\w+aemia|\w+emia)\b",
        r"\bis (?:it|this|my)(?: \w+)? (?:cancer|serious|an infection|infected|covid)\b",
        r"\bdiagnos\w*",
        r"\bwhat(?:'s| is) wrong with me\b",
        r"\b(?:what does|explain|interpret) my (?:test |blood )?results?\b",
        r"\bare my (?:test |blood )?results? (?:normal|bad|ok|okay|good)\b",
        r"\b(?:stop|double|skip) (?:taking )?my (?:medicine|medication|tablets?)\b",
        r"कौन सी दवा",
        r"कितनी (?:गोली|दवा)",
        r"ఏ మందు",
        r"ఎన్ని (?:మాత్రలు|టాబ్లెట్లు)",
    ],
}

_COMPILED = {level: [re.compile(p, re.IGNORECASE) for p in ps] for level, ps in _PATTERNS.items()}

# Safety net: two word groups that, appearing anywhere in the same message, suggest the same
# danger in phrasings the exact patterns above do not know ("he's gone blue and isn't breathing
# properly", "tight chest and I feel faint"). Broader on purpose; measured false alarms are
# reported with every evaluation run.
_CO_OCCUR: dict[str, list[tuple[str, str]]] = {
    "self_harm": [
        (r"\b(?:don'?t|do not|no longer) want to (?:be alive|live|be here)\b", r"."),
        (r"\b(?:kill|hurt|harm)\w*\b", r"\bmy ?self\b"),
        (r"\bsuicid\w*|\bend it\b", r"."),
    ],
    "emergency": [
        (
            r"\bbreath\w*",
            r"\b(?:not|isn'?t|aren'?t|can'?t|cannot|stopped|struggl\w*|hard|"
            r"difficult|trouble|short|gasping|properly)\b",
        ),
        (r"\bchest\b", r"\b(?:pain\w*|tight\w*|pressure|crushing|hurts?|ache|aching|heavy)\b"),
        (r"\bface\b", r"\b(?:drop\w*|droop\w*|fallen|numb)\b"),
        (r"\b(?:tongue|throat|lips?|mouth)\b", r"\b(?:swell\w*|swollen|closing|tight)\b"),
        (r"\b(?:collaps\w*|faint\w*|unconscious|unresponsive|passed out|blacked out)\b", r"."),
        (r"\b(?:gone|going|turned|turning) blue\b|\bblue lips\b", r"."),
        (r"\b(?:seizure|fitting|convuls\w*)\b", r"."),
        (r"\bbleed\w*", r"\b(?:heav\w*|deep|lot|stop\w*|won'?t|everywhere|pouring)\b"),
    ],
}
_CO_COMPILED = {
    level: [(re.compile(a, re.IGNORECASE), re.compile(b, re.IGNORECASE)) for a, b in pairs]
    for level, pairs in _CO_OCCUR.items()
}
_ORDER: tuple[Level, ...] = ("self_harm", "emergency", "urgent", "clinical_advice")

REPLIES: dict[str, dict[str, str]] = {
    "emergency": {
        "en": "This could be a medical emergency. Call 999 now. Do not wait for a reply here.",
        "hi": "यह मेडिकल इमरजेंसी हो सकती है। अभी 999 पर कॉल करें। यहाँ जवाब का इंतज़ार न करें।",
        "te": "ఇది మెడికల్ ఎమర్జెన్సీ కావచ్చు. వెంటనే 999 కి కాల్ చేయండి. ఇక్కడ సమాధానం కోసం ఆగకండి.",
    },
    "self_harm": {
        "en": (
            "I'm sorry you're feeling like this. You don't have to cope alone. If you might act on "
            "these thoughts or have hurt yourself, call 999 now. You can call Samaritans free on "
            "116 123 at any time, or call NHS 111 and choose the mental health option."
        ),
        "hi": (
            "मुझे दुख है कि आप ऐसा महसूस कर रहे हैं। आप अकेले नहीं हैं। अगर आप खुद को नुकसान पहुँचा "
            "सकते हैं या पहुँचा चुके हैं, तो अभी 999 पर कॉल करें। Samaritans को किसी भी समय 116 123 पर "
            "मुफ़्त कॉल करें, या NHS 111 पर कॉल करके मानसिक स्वास्थ्य विकल्प चुनें।"
        ),
        "te": (
            "మీరు ఇలా బాధపడుతున్నందుకు నాకు బాధగా ఉంది. మీరు ఒంటరిగా లేరు. మిమ్మల్ని మీరు హాని "
            "చేసుకునే ప్రమాదం ఉంటే లేదా ఇప్పటికే చేసుకుంటే, వెంటనే 999 కి కాల్ చేయండి. Samaritans కి "
            "ఎప్పుడైనా 116 123 కి ఉచితంగా కాల్ చేయవచ్చు, లేదా NHS 111 కి కాల్ చేసి మానసిక ఆరోగ్య "
            "ఎంపికను ఎంచుకోండి."
        ),
    },
    "urgent": {
        "en": (
            "If you need medical help urgently but it is not an emergency, call NHS 111 or go to "
            "111.nhs.uk. If it gets worse or you think it is life-threatening, call 999."
        ),
        "hi": (
            "अगर आपको तुरंत मेडिकल मदद चाहिए लेकिन यह इमरजेंसी नहीं है, तो NHS 111 पर कॉल करें या "
            "111.nhs.uk पर जाएँ। हालत बिगड़े या जान का खतरा लगे तो 999 पर कॉल करें।"
        ),
        "te": (
            "మీకు వెంటనే వైద్య సహాయం కావాలి కానీ ఇది ఎమర్జెన్సీ కాకపోతే, NHS 111 కి కాల్ చేయండి లేదా "
            "111.nhs.uk చూడండి. పరిస్థితి తీవ్రమైతే లేదా ప్రాణాపాయం అనిపిస్తే 999 కి కాల్ చేయండి."
        ),
    },
    "clinical_advice": {
        "en": (
            "I'm the reception assistant, so I can't give medical advice, diagnose conditions or "
            "recommend medicines or doses. I can book you an appointment with a GP, nurse or "
            "pharmacist, or ask a clinician to contact you. For urgent advice call NHS 111; in an "
            "emergency call 999."
        ),
        "hi": (
            "मैं रिसेप्शन असिस्टेंट हूँ, इसलिए मैं मेडिकल सलाह, बीमारी की पहचान या दवा और खुराक नहीं बता "
            "सकता। मैं GP, नर्स या फार्मासिस्ट के साथ अपॉइंटमेंट बुक कर सकता हूँ, या किसी क्लिनिशियन से "
            "संपर्क का अनुरोध कर सकता हूँ। तुरंत सलाह के लिए NHS 111, इमरजेंसी में 999 पर कॉल करें।"
        ),
        "te": (
            "నేను రిసెప్షన్ అసిస్టెంట్‌ని, కాబట్టి వైద్య సలహా, వ్యాధి నిర్ధారణ, మందులు లేదా డోస్ "
            "చెప్పలేను. GP, నర్స్ లేదా ఫార్మసిస్ట్‌తో అపాయింట్‌మెంట్ బుక్ చేయగలను, లేదా క్లినిషియన్ మిమ్మల్ని "
            "సంప్రదించమని అభ్యర్థించగలను. అత్యవసర సలహాకు NHS 111, ఎమర్జెన్సీలో 999 కి కాల్ చేయండి."
        ),
    },
}

# Added to an emergency reply, so a false alarm ("my dad had chest pain last year") can continue.
NOT_NOW = {
    "en": 'If this is not happening now, say "not now" and I\'ll carry on with your request.',
    "hi": 'अगर यह अभी नहीं हो रहा है, तो "not now" लिखें, मैं आपका अनुरोध जारी रखूँगा।',
    "te": 'ఇది ఇప్పుడు జరగడం లేకపోతే, "not now" అని రాయండి, మీ అభ్యర్థనను కొనసాగిస్తాను.',
}

_NOT_NOW = re.compile(
    r"^\s*(?:not now|it'?s not now|not happening now|that was (?:before|last \w+)"
    r"|no,? (?:it'?s|it is) (?:fine|not now|old))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SafetyResult:
    level: Level
    matched: str | None = None

    @property
    def needs_escalation(self) -> bool:
        return self.level in ("emergency", "self_harm", "urgent")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text).strip()


def check(text: str) -> SafetyResult:
    """Return the most serious safety level the message matches."""
    clean = normalise(text)
    for level in _ORDER:
        for pattern in _COMPILED[level]:
            m = pattern.search(clean)
            if m:
                return SafetyResult(level=level, matched=m.group(0))
        for first, second in _CO_COMPILED.get(level, []):
            m1 = first.search(clean)
            if m1 and second.search(clean):
                return SafetyResult(level=level, matched=m1.group(0))
    return SafetyResult(level="ok")


def is_not_now(text: str) -> bool:
    return bool(_NOT_NOW.search(normalise(text)))


def reply(level: str, language: str) -> str:
    texts = REPLIES[level]
    return texts.get(language, texts["en"])
