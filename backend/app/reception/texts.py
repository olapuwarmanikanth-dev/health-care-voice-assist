"""Fixed receptionist replies in English, Hindi and Telugu.

Flow replies are templates, not model output, so a booking question or a confirmation always
says exactly what the system did. Information answers come from the approved documents (RAG).
"""

from __future__ import annotations

TEXTS: dict[str, dict[str, str]] = {
    "welcome": {
        "en": (
            "Hello, I'm the CareDesk reception assistant for {practice}. I can help you book, "
            "change or cancel an appointment, and answer questions about the practice. I can't "
            "give medical advice. In an emergency call 999."
        ),
        "hi": (
            "नमस्ते, मैं {practice} का CareDesk रिसेप्शन असिस्टेंट हूँ। मैं अपॉइंटमेंट बुक करने, बदलने "
            "या रद्द करने में और प्रैक्टिस के बारे में सवालों में मदद कर सकता हूँ। मैं मेडिकल सलाह नहीं दे "
            "सकता। इमरजेंसी में 999 पर कॉल करें।"
        ),
        "te": (
            "నమస్తే, నేను {practice} యొక్క CareDesk రిసెప్షన్ అసిస్టెంట్‌ని. అపాయింట్‌మెంట్ బుక్ చేయడం, "
            "మార్చడం లేదా రద్దు చేయడంలో, ప్రాక్టీస్ గురించి ప్రశ్నలకు సహాయం చేయగలను. వైద్య సలహా "
            "ఇవ్వలేను. ఎమర్జెన్సీలో 999 కి కాల్ చేయండి."
        ),
    },
    "clarify": {
        "en": (
            "Sorry, I'm not sure what you need. Would you like to book, change or cancel an "
            "appointment, ask about a prescription or test results, ask about the practice, or "
            "speak to a receptionist?"
        ),
        "hi": (
            "माफ़ कीजिए, मैं समझ नहीं पाया। क्या आप अपॉइंटमेंट बुक, बदलना या रद्द करना चाहते हैं, दवा की "
            "पर्ची या टेस्ट रिज़ल्ट के बारे में पूछना चाहते हैं, प्रैक्टिस के बारे में जानना चाहते हैं, या "
            "रिसेप्शनिस्ट से बात करना चाहते हैं?"
        ),
        "te": (
            "క్షమించండి, మీకు ఏమి కావాలో అర్థం కాలేదు. అపాయింట్‌మెంట్ బుక్ చేయాలా, మార్చాలా, రద్దు "
            "చేయాలా? ప్రిస్క్రిప్షన్ లేదా టెస్ట్ ఫలితాల గురించి అడగాలా? ప్రాక్టీస్ గురించి తెలుసుకోవాలా? "
            "లేదా రిసెప్షనిస్ట్‌తో మాట్లాడాలా?"
        ),
    },
    "handover": {
        "en": (
            "I've passed this to the reception team with a short summary. A member of staff will "
            "contact you. Your reference is {ref}."
        ),
        "hi": (
            "मैंने यह संक्षिप्त जानकारी के साथ रिसेप्शन टीम को भेज दिया है। स्टाफ़ का कोई सदस्य आपसे "
            "संपर्क करेगा। आपका रेफ़रेंस {ref} है।"
        ),
        "te": ("దీనిని చిన్న సారాంశంతో రిసెప్షన్ టీమ్‌కి పంపించాను. సిబ్బందిలో ఒకరు మిమ్మల్ని సంప్రదిస్తారు. మీ రిఫరెన్స్ {ref}."),
    },
    "safety_flagged": {
        "en": "I have also flagged this to the reception team as {priority} priority.",
        "hi": "मैंने इसे रिसेप्शन टीम को {priority} प्राथमिकता के साथ भी भेज दिया है।",
        "te": "దీనిని రిసెప్షన్ టీమ్‌కి {priority} ప్రాధాన్యతతో కూడా తెలియజేశాను.",
    },
    "not_now_ack": {
        "en": "Thank you for letting me know. How can I help?",
        "hi": "बताने के लिए धन्यवाद। मैं आपकी क्या मदद कर सकता हूँ?",
        "te": "తెలియజేసినందుకు ధన్యవాదాలు. నేను ఎలా సహాయం చేయగలను?",
    },
    "no_evidence": {
        "en": ("I can't confirm that from the practice's approved information, so I won't guess. "),
        "hi": "मैं प्रैक्टिस की स्वीकृत जानकारी से इसकी पुष्टि नहीं कर सकता, इसलिए अनुमान नहीं लगाऊँगा। ",
        "te": "ప్రాక్టీస్ ఆమోదించిన సమాచారం నుండి దీన్ని నిర్ధారించలేను, అందుకే ఊహించి చెప్పను. ",
    },
    "info_language_note": {
        "en": "",
        "hi": "(प्रैक्टिस के दस्तावेज़ अंग्रेज़ी में हैं, इसलिए यह जवाब अंग्रेज़ी में है।)\n",
        "te": "(ప్రాక్టీస్ పత్రాలు ఇంగ్లీష్‌లో ఉన్నాయి, అందుకే ఈ సమాధానం ఇంగ్లీష్‌లో ఉంది.)\n",
    },
    "ask_department": {
        "en": "Who would you like to see: a GP, a nurse, a blood test, or the pharmacist?",
        "hi": "आप किससे मिलना चाहते हैं: GP, नर्स, ब्लड टेस्ट, या फार्मासिस्ट?",
        "te": "మీరు ఎవరిని కలవాలనుకుంటున్నారు: GP, నర్స్, బ్లడ్ టెస్ట్, లేదా ఫార్మసిస్ట్?",
    },
    "ask_date": {
        "en": 'Which day would suit you? For example "tomorrow", "Friday" or "30/12".',
        "hi": 'आपके लिए कौन सा दिन ठीक रहेगा? जैसे "tomorrow", "Friday" या "30/12"।',
        "te": 'మీకు ఏ రోజు సరిపోతుంది? ఉదాహరణకు "tomorrow", "Friday" లేదా "30/12".',
    },
    "offer_slots": {
        "en": "These {department} times are free on {day}:\n{options}\nReply with a number.",
        "hi": "{day} को {department} के ये समय खाली हैं:\n{options}\nकोई एक नंबर लिखें।",
        "te": "{day} న {department} కి ఈ సమయాలు ఖాళీగా ఉన్నాయి:\n{options}\nఒక నంబర్ రాయండి.",
    },
    "no_slots": {
        "en": (
            "There are no free {department} times on {day}. Would another day suit you? The "
            "next free time is {next}."
        ),
        "hi": (
            "{day} को {department} का कोई समय खाली नहीं है। अगला खाली समय {next} है। कोई और दिन बताएँ?"
        ),
        "te": ("{day} న {department} కి ఖాళీ సమయం లేదు. తదుపరి ఖాళీ సమయం {next}. వేరే రోజు చెప్పగలరా?"),
    },
    "no_slots_at_all": {
        "en": "There are no free {department} times in the next two weeks. ",
        "hi": "अगले दो हफ़्तों में {department} का कोई समय खाली नहीं है। ",
        "te": "వచ్చే రెండు వారాల్లో {department} కి ఖాళీ సమయం లేదు. ",
    },
    "pick_number": {
        "en": "Please reply with one of the numbers shown, or tell me another day.",
        "hi": "कृपया दिखाए गए नंबरों में से एक लिखें, या कोई और दिन बताएँ।",
        "te": "చూపిన నంబర్లలో ఒకటి రాయండి, లేదా వేరే రోజు చెప్పండి.",
    },
    "confirm_booking": {
        "en": "Shall I send a request for {slot}? Reply yes or no.",
        "hi": "क्या मैं {slot} के लिए अनुरोध भेजूँ? हाँ (yes) या नहीं (no) लिखें।",
        "te": "{slot} కోసం అభ్యర్థన పంపమంటారా? yes లేదా no అని రాయండి.",
    },
    "booked": {
        "en": (
            'Done: your request {ref} for {slot} has been sent. Its status is "requested" until '
            "the reception team confirms it; you can ask me for its status at any time."
        ),
        "hi": (
            "हो गया: {slot} के लिए आपका अनुरोध {ref} भेज दिया गया है। रिसेप्शन टीम की पुष्टि तक इसकी "
            'स्थिति "requested" रहेगी; आप कभी भी स्थिति पूछ सकते हैं।'
        ),
        "te": (
            "పూర్తయింది: {slot} కోసం మీ అభ్యర్థన {ref} పంపబడింది. రిసెప్షన్ టీమ్ నిర్ధారించే వరకు దాని "
            'స్థితి "requested" గా ఉంటుంది; ఎప్పుడైనా స్థితి అడగవచ్చు.'
        ),
    },
    "slot_taken": {
        "en": "Sorry, that time was just taken by someone else. Here are the times still free.",
        "hi": "माफ़ कीजिए, वह समय अभी किसी और ने ले लिया। ये समय अभी भी खाली हैं।",
        "te": "క్షమించండి, ఆ సమయం ఇప్పుడే వేరొకరు తీసుకున్నారు. ఇంకా ఖాళీగా ఉన్న సమయాలు ఇవి.",
    },
    "declined": {
        "en": "OK, I haven't sent anything. Is there anything else I can help with?",
        "hi": "ठीक है, मैंने कुछ नहीं भेजा। क्या मैं और कुछ मदद कर सकता हूँ?",
        "te": "సరే, నేను ఏమీ పంపలేదు. ఇంకా ఏమైనా సహాయం కావాలా?",
    },
    "yes_or_no": {
        "en": "Please reply yes or no.",
        "hi": "कृपया हाँ (yes) या नहीं (no) लिखें।",
        "te": "దయచేసి yes లేదా no అని రాయండి.",
    },
    "no_appointments": {
        "en": "You have no upcoming appointments or requests.",
        "hi": "आपका कोई आने वाला अपॉइंटमेंट या अनुरोध नहीं है।",
        "te": "మీకు రాబోయే అపాయింట్‌మెంట్లు లేదా అభ్యర్థనలు లేవు.",
    },
    "list_appointments": {
        "en": "Your upcoming appointments and requests:\n{items}",
        "hi": "आपके आने वाले अपॉइंटमेंट और अनुरोध:\n{items}",
        "te": "మీ రాబోయే అపాయింట్‌మెంట్లు మరియు అభ్యర్థనలు:\n{items}",
    },
    "which_appointment": {
        "en": "Which appointment do you mean?\n{items}\nReply with a number or the reference.",
        "hi": "आप किस अपॉइंटमेंट की बात कर रहे हैं?\n{items}\nनंबर या रेफ़रेंस लिखें।",
        "te": "మీరు ఏ అపాయింట్‌మెంట్ గురించి అడుగుతున్నారు?\n{items}\nనంబర్ లేదా రిఫరెన్స్ రాయండి.",
    },
    "confirm_cancel": {
        "en": "Shall I cancel {ref} ({slot})? Reply yes or no.",
        "hi": "क्या मैं {ref} ({slot}) रद्द करूँ? हाँ (yes) या नहीं (no) लिखें।",
        "te": "{ref} ({slot}) రద్దు చేయమంటారా? yes లేదా no అని రాయండి.",
    },
    "cancelled": {
        "en": "{ref} is cancelled and the time has been released.",
        "hi": "{ref} रद्द कर दिया गया है और वह समय खाली कर दिया गया है।",
        "te": "{ref} రద్దు చేయబడింది, ఆ సమయం ఖాళీ చేయబడింది.",
    },
    "reschedule_start": {
        "en": (
            "Let's find a new time for {ref} ({slot}). The old time stays booked until you "
            "pick a new one."
        ),
        "hi": ("{ref} ({slot}) के लिए नया समय ढूँढते हैं। नया समय चुनने तक पुराना समय बना रहेगा।"),
        "te": ("{ref} ({slot}) కోసం కొత్త సమయం చూద్దాం. కొత్తది ఎంచుకునే వరకు పాత సమయం అలాగే ఉంటుంది."),
    },
    "rescheduled": {
        "en": (
            "Done: {old} is cancelled and your new request {ref} for {slot} has been sent. It "
            'stays "requested" until the reception team confirms it.'
        ),
        "hi": (
            "हो गया: {old} रद्द हो गया और {slot} के लिए आपका नया अनुरोध {ref} भेज दिया गया है। रिसेप्शन "
            'टीम की पुष्टि तक यह "requested" रहेगा।'
        ),
        "te": (
            "పూర్తయింది: {old} రద్దయింది, {slot} కోసం మీ కొత్త అభ్యర్థన {ref} పంపబడింది. రిసెప్షన్ టీమ్ "
            'నిర్ధారించే వరకు ఇది "requested" గా ఉంటుంది.'
        ),
    },
    "not_found_ref": {
        "en": "I couldn't find an active appointment with that reference.",
        "hi": "उस रेफ़रेंस के साथ कोई सक्रिय अपॉइंटमेंट नहीं मिला।",
        "te": "ఆ రిఫరెన్స్‌తో యాక్టివ్ అపాయింట్‌మెంట్ కనబడలేదు.",
    },
    "staff_only_booking": {
        "en": "Appointment booking in this chat is for patient accounts.",
        "hi": "इस चैट में अपॉइंटमेंट बुकिंग केवल मरीज़ खातों के लिए है।",
        "te": "ఈ చాట్‌లో అపాయింట్‌మెంట్ బుకింగ్ పేషెంట్ ఖాతాలకు మాత్రమే.",
    },
}

DEPARTMENT_NAMES = {
    "gp": {"en": "GP", "hi": "GP", "te": "GP"},
    "nurse": {"en": "nurse", "hi": "नर्स", "te": "నర్స్"},
    "blood_test": {"en": "blood test", "hi": "ब्लड टेस्ट", "te": "బ్లడ్ టెస్ట్"},
    "pharmacist": {"en": "pharmacist", "hi": "फार्मासिस्ट", "te": "ఫార్మసిస్ట్"},
}

STATUS_NAMES = {
    "requested": {"en": "requested", "hi": "अनुरोधित", "te": "అభ్యర్థించబడింది"},
    "confirmed": {"en": "confirmed", "hi": "पुष्ट", "te": "నిర్ధారించబడింది"},
}

PRIORITY_NAMES = {
    "emergency": {"en": "emergency", "hi": "इमरजेंसी", "te": "ఎమర్జెన్సీ"},
    "high": {"en": "high", "hi": "उच्च", "te": "అధిక"},
    "normal": {"en": "normal", "hi": "सामान्य", "te": "సాధారణ"},
}


def t(key: str, language: str, **values: str) -> str:
    texts = TEXTS[key]
    return texts.get(language, texts["en"]).format(**values)


def name(table: dict[str, dict[str, str]], key: str, language: str) -> str:
    return table[key].get(language, table[key]["en"])
