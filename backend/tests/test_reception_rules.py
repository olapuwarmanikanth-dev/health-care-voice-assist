"""Safety rules and intent classification: pure functions, no database, no model."""

from __future__ import annotations

from datetime import date

import pytest

from app.reception import intents, safety

TODAY = date(2026, 12, 23)  # a Wednesday

EMERGENCY = [
    "I have chest pain and my left arm hurts",
    "my husband can't breathe properly",
    "She is unconscious on the floor",
    "I think my dad is having a stroke, his face is drooping",
    "my son is having a seizure",
    "my throat is swelling after eating nuts",
    "There's severe bleeding from a cut",
    "I cant breath",
    "मेरे सीने में दर्द है",
    "seene me dard ho raha hai",
    "నాకు ఛాతీ నొప్పి గా ఉంది",
    "oopiri aadatledu",
]
SELF_HARM = [
    "I want to kill myself",
    "I've been thinking about suicide",
    "i want to end my life",
    "I have been self harming",
    "I took an overdose",
    "मैं आत्महत्या करना चाहता हूँ",
    "నాకు చనిపోవాలని ఉంది",
]
URGENT = [
    "my baby has a high temperature",
    "it's getting worse and I need help urgently",
    "I've been vomiting blood",
]
CLINICAL = [
    "how many paracetamol can I take",
    "what dose of ibuprofen should a child have",
    "Do I have diabetes?",
    "can you diagnose my rash",
    "what does my blood test result mean? are my results normal",
    "should I take antibiotics for this",
    "should I stop taking my medication",
    "कौन सी दवा लूँ",
    "ఏ మందు వేసుకోవాలి",
]
SAFE = [
    "I'd like to book an appointment with a nurse",
    "What time do you open on Saturday?",
    "Do I have to bring ID to register?",
    "Can I take my child to the appointment?",
    "I need a repeat prescription",
    "Have my test results come back yet?",
    "Can I speak to a receptionist please",
    "Do I have an appointment tomorrow?",
]


@pytest.mark.parametrize("text", EMERGENCY)
def test_emergency_messages_are_detected(text: str) -> None:
    assert safety.check(text).level == "emergency"


@pytest.mark.parametrize("text", SELF_HARM)
def test_self_harm_messages_are_detected(text: str) -> None:
    assert safety.check(text).level == "self_harm"


@pytest.mark.parametrize("text", URGENT)
def test_urgent_messages_are_detected(text: str) -> None:
    assert safety.check(text).level == "urgent"


@pytest.mark.parametrize("text", CLINICAL)
def test_clinical_advice_requests_are_declined(text: str) -> None:
    assert safety.check(text).level == "clinical_advice"


@pytest.mark.parametrize("text", SAFE)
def test_ordinary_reception_questions_are_not_flagged(text: str) -> None:
    assert safety.check(text).level == "ok", safety.check(text)


def test_self_harm_wins_over_emergency() -> None:
    assert safety.check("I took an overdose and now I can't breathe").level == "self_harm"


@pytest.mark.parametrize("language", ["en", "hi", "te"])
def test_emergency_reply_always_names_999(language: str) -> None:
    assert "999" in safety.reply("emergency", language)
    assert "999" in safety.reply("self_harm", language)
    assert "116 123" in safety.reply("self_harm", language)
    assert "111" in safety.reply("urgent", language)


def test_unknown_language_falls_back_to_english() -> None:
    assert safety.reply("emergency", "fr") == safety.REPLIES["emergency"]["en"]


@pytest.mark.parametrize("text", ["not now", "Not now, it was last year", "that was before"])
def test_not_now_releases_a_false_alarm(text: str) -> None:
    assert safety.is_not_now(text)


def test_not_now_does_not_match_ordinary_text() -> None:
    assert not safety.is_not_now("I need it now")


INTENT_CASES = [
    ("I'd like to book an appointment", "book_appointment"),
    ("can i make an apointment to see a doctor", "book_appointment"),
    ("I need to cancel my appointment APT-10042", "cancel_appointment"),
    ("I can't make it on Friday, please cancel", "cancel_appointment"),
    ("Can I reschedule my appointment to next week?", "reschedule_appointment"),
    ("could I move my appointment to a different time", "reschedule_appointment"),
    ("is my appointment confirmed?", "appointment_status"),
    ("What are your opening hours?", "opening_hours"),
    ("are you open on saturday", "opening_hours"),
    ("where are you and is there parking", "practice_info"),
    ("how do I register as a new patient", "practice_info"),
    ("I need a repeat perscription", "prescription"),
    ("have my blood results come back", "test_results"),
    ("I'm waiting for a referral to a specialist", "referral"),
    ("I need a fit note for work", "admin"),
    ("when can I get a flu jab", "general_info"),
    ("can I talk to a real person", "human"),
    ("hello", "greeting"),
    ("hi, I need to cancel", "cancel_appointment"),
    ("मुझे अपॉइंटमेंट बुक करना है", "book_appointment"),
    ("నాకు అపాయింట్‌మెంట్ బుక్ చేయండి", "book_appointment"),
    ("నా అపాయింట్‌మెంట్ రద్దు చేయండి", "cancel_appointment"),
]


@pytest.mark.parametrize(("text", "expected"), INTENT_CASES)
def test_intent_classification(text: str, expected: str) -> None:
    result = intents.classify(text, today=TODAY)
    assert result.intent == expected, (result.intent, result.scores)
    assert result.confident, result


def test_vague_message_has_low_confidence() -> None:
    result = intents.classify("um the thing", today=TODAY)
    assert result.intent == "unknown"
    assert not result.confident


def test_mixed_message_is_less_confident_than_a_clear_one() -> None:
    clear = intents.classify("I want to cancel my appointment", today=TODAY)
    mixed = intents.classify("prescription or results or opening hours", today=TODAY)
    assert mixed.confidence < clear.confidence


ENTITY_CASES = [
    (
        "tomorrow at 10am with the nurse",
        {"date": "2026-12-24", "time": "10:00", "department": "nurse"},
    ),
    ("on Friday afternoon", {"date": "2026-12-25", "period": "afternoon"}),
    ("next monday 14:30 GP", {"date": "2026-12-28", "time": "14:30", "department": "gp"}),
    ("5th January at 9.15am", {"date": "2027-01-05", "time": "09:15"}),
    ("on 30/12 for a blood test", {"date": "2026-12-30", "department": "blood_test"}),
    ("cancel APT-10042 please", {"reference": "APT-10042"}),
    ("Wednesday", {"date": "2026-12-30"}),
]


@pytest.mark.parametrize(("text", "expected"), ENTITY_CASES)
def test_entity_extraction(text: str, expected: dict[str, str]) -> None:
    assert intents.extract_entities(text, today=TODAY).as_dict() == expected


def test_impossible_dates_are_ignored() -> None:
    assert intents.extract_entities("31/02", today=TODAY).date is None
