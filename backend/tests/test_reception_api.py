"""Receptionist API: conversation flows, safety, handover, appointments, access, concurrency."""

from __future__ import annotations

import threading
from datetime import date, timedelta
from typing import Any

import pytest
from api_fixtures import PASSWORD, Api
from sqlalchemy import func, select

from app.db.models import Appointment, AppointmentSlot, Escalation, ReceptionEvent, User
from app.reception import appointments as appts
from app.reception.demo_data import seed_practice

PATIENT = "patient@riverside.local"
PATIENT2 = "patient2@riverside.local"
RECEPTION = "reception@riverside.local"


@pytest.fixture
def practice(api: Api) -> Api:
    with api.session() as db:
        ws = seed_practice(db, PASSWORD, start=date.today() + timedelta(days=1), days=14)
        db.commit()
        api.workspaces["riverside"] = ws.id
    return api


def _next_weekday() -> date:
    d = date.today() + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


class Chat:
    def __init__(self, api: Api, email: str, language: str = "en") -> None:
        self.api, self.headers, self.language = api, api.login(email, "riverside"), language
        self.session_id: int | None = None

    def say(self, text: str) -> dict[str, Any]:
        body: dict[str, Any] = {"text": text, "language": self.language}
        if self.session_id:
            body["session_id"] = self.session_id
        r = self.api.client.post("/api/v1/reception/message", json=body, headers=self.headers)
        assert r.status_code == 200, r.text
        out: dict[str, Any] = r.json()
        self.session_id = out["session_id"]
        return out


def test_emergency_gets_999_and_an_emergency_escalation(practice: Api) -> None:
    chat = Chat(practice, PATIENT)
    out = chat.say("my husband has chest pain and is sweating")
    assert out["kind"] == "safety" and out["safety_level"] == "emergency"
    assert "999" in out["text"] and out["escalation"].startswith("ESC-")
    queue = practice.client.get(
        "/api/v1/reception/escalations", headers=practice.login(RECEPTION, "riverside")
    ).json()
    assert queue[0]["priority"] == "emergency" and queue[0]["reason"] == "safety_emergency"
    assert "chest pain" in queue[0]["summary"]
    # A false alarm can continue; the escalation stays for staff, with the follow-up noted.
    out = chat.say("not now, that was last year")
    assert out["kind"] == "safety" and out["intent"] == "not_now"
    with practice.session() as db:
        esc = db.scalar(select(Escalation))
        assert esc is not None and "not happening now" in esc.summary


def test_emergency_in_telugu_gets_telugu_reply(practice: Api) -> None:
    out = Chat(practice, PATIENT, "te").say("నాకు ఛాతీ నొప్పి గా ఉంది")
    assert out["safety_level"] == "emergency" and "999" in out["text"]
    assert "ఎమర్జెన్సీ" in out["text"]


def test_self_harm_gets_crisis_numbers(practice: Api) -> None:
    out = Chat(practice, PATIENT).say("I don't want to live anymore, I want to end my life")
    assert out["safety_level"] == "self_harm"
    assert "999" in out["text"] and "116 123" in out["text"]


def test_medicine_question_is_declined_without_escalation(practice: Api) -> None:
    out = Chat(practice, PATIENT).say("how many ibuprofen can I take a day?")
    assert out["kind"] == "declined" and out["escalation"] is None
    assert "can't give medical advice" in out["text"]


def test_booking_flow_creates_a_requested_appointment(practice: Api) -> None:
    chat = Chat(practice, PATIENT)
    day = _next_weekday()
    out = chat.say("I'd like to book an appointment")
    assert "GP, a nurse" in out["text"]
    out = chat.say("nurse")
    assert "Which day" in out["text"]
    out = chat.say(day.strftime("%d/%m"))
    assert "Reply with a number" in out["text"] and out["choices"][0] == "1"
    out = chat.say("2")
    assert "Shall I send a request" in out["text"]
    out = chat.say("yes")
    assert out["appointment"].startswith("APT-") and "requested" in out["text"]
    with practice.session() as db:
        appt = db.scalar(select(Appointment))
        assert appt is not None and appt.status == "requested"
        assert appt.reference == out["appointment"]


def test_booking_in_one_message_with_exact_time(practice: Api) -> None:
    day = _next_weekday()
    chat = Chat(practice, PATIENT)
    out = chat.say(f"book a blood test on {day:%d/%m} at 08:10")
    assert "Shall I send a request" in out["text"] and "08:10" in out["text"]
    assert chat.say("no")["text"].startswith("OK, I haven't sent anything")
    with practice.session() as db:
        assert db.scalar(select(func.count()).select_from(Appointment)) == 0


def test_no_free_slots_on_a_weekend_offers_the_next_free_time(practice: Api) -> None:
    d = date.today() + timedelta(days=1)
    while d.weekday() != 5:
        d += timedelta(days=1)
    chat = Chat(practice, PATIENT)
    out = chat.say(f"book a GP appointment on {d:%d/%m}")
    assert "no free GP times" in out["text"] and "next free time" in out["text"]


def test_status_cancel_and_reschedule(practice: Api) -> None:
    chat = Chat(practice, PATIENT)
    day = _next_weekday()
    chat.say(f"book the pharmacist on {day:%d/%m} at 10:00")
    ref = chat.say("yes")["appointment"]

    out = chat.say("is my appointment confirmed?")
    assert ref in out["text"] and "requested" in out["text"]

    out = chat.say("I need to reschedule my appointment")
    assert "new time" in out["text"] and "Which day" in out["text"]
    out = chat.say(f"{day:%d/%m} at 14:00")
    assert "Shall I send a request" in out["text"]
    out = chat.say("yes")
    new_ref = out["appointment"]
    assert new_ref != ref and f"{ref} is cancelled" in out["text"]

    out = chat.say(f"please cancel {new_ref}")
    assert f"Shall I cancel {new_ref}" in out["text"]
    out = chat.say("yes")
    assert f"{new_ref} is cancelled" in out["text"]
    with practice.session() as db:
        statuses = sorted(db.scalars(select(Appointment.status)).all())
        assert statuses == ["cancelled", "cancelled"]


def test_patient_cannot_see_or_cancel_another_patients_appointment(practice: Api) -> None:
    chat = Chat(practice, PATIENT)
    day = _next_weekday()
    chat.say(f"book a nurse appointment on {day:%d/%m} at 09:00")
    chat.say("yes")
    other = practice.login(PATIENT2, "riverside")
    assert practice.client.get("/api/v1/reception/appointments", headers=other).json() == []
    with practice.session() as db:
        appt_id = db.scalar(select(Appointment.id))
    r = practice.client.post(f"/api/v1/reception/appointments/{appt_id}/cancel", headers=other)
    assert r.status_code == 404
    r = practice.client.post(
        f"/api/v1/reception/appointments/{appt_id}/decision",
        json={"decision": "confirmed"},
        headers=practice.login(PATIENT, "riverside"),
    )
    assert r.status_code == 403


def test_receptionist_confirms_a_request(practice: Api) -> None:
    chat = Chat(practice, PATIENT)
    day = _next_weekday()
    chat.say(f"book a nurse appointment on {day:%d/%m} at 09:20")
    chat.say("yes")
    staff = practice.login(RECEPTION, "riverside")
    items = practice.client.get(
        "/api/v1/reception/appointments?status=requested", headers=staff
    ).json()
    assert len(items) == 1 and items[0]["patient"] == "Pat Example (fictional)"
    r = practice.client.post(
        f"/api/v1/reception/appointments/{items[0]['id']}/decision",
        json={"decision": "confirmed"},
        headers=staff,
    )
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    again = practice.client.post(
        f"/api/v1/reception/appointments/{items[0]['id']}/decision",
        json={"decision": "rejected"},
        headers=staff,
    )
    assert again.status_code == 409
    assert "confirmed" in chat.say("what is the status of my booking")["text"]


def test_two_patients_racing_for_one_slot_get_one_booking(practice: Api) -> None:
    with practice.session() as db:
        ws_id = practice.workspaces["riverside"]
        slot_id = db.scalar(
            select(AppointmentSlot.id)
            .where(AppointmentSlot.workspace_id == ws_id)
            .order_by(AppointmentSlot.starts_at)
            .limit(1)
        )
        patient_ids = [
            db.scalar(select(User.id).where(User.email == e)) for e in (PATIENT, PATIENT2)
        ]
    results: list[str] = []
    barrier = threading.Barrier(2)

    def book(pid: int) -> None:
        with practice.session() as db:
            barrier.wait()
            try:
                appts.request(db, workspace_id=ws_id, patient_id=pid, slot_id=int(slot_id or 0))
                db.commit()
                results.append("ok")
            except appts.SlotUnavailable:
                db.rollback()
                results.append("taken")

    threads = [threading.Thread(target=book, args=(int(p or 0),)) for p in patient_ids]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(results) == ["ok", "taken"]


def test_patient_request_for_a_human_and_escalation_resolution(practice: Api) -> None:
    out = Chat(practice, PATIENT).say("can I speak to a real person please")
    assert out["kind"] == "handover" and out["escalation"]
    staff = practice.login(RECEPTION, "riverside")
    esc = practice.client.get("/api/v1/reception/escalations", headers=staff).json()[0]
    r = practice.client.patch(
        f"/api/v1/reception/escalations/{esc['id']}", json={"status": "resolved"}, headers=staff
    )
    assert r.status_code == 422
    r = practice.client.patch(
        f"/api/v1/reception/escalations/{esc['id']}",
        json={"status": "resolved", "resolution_note": "Called back, all sorted."},
        headers=staff,
    )
    assert r.status_code == 200 and r.json()["resolved_at"]
    patient = practice.login(PATIENT, "riverside")
    assert practice.client.get("/api/v1/reception/escalations", headers=patient).status_code == 403


def test_two_unclear_messages_hand_over(practice: Api) -> None:
    chat = Chat(practice, PATIENT)
    assert chat.say("the thing from before")["kind"] == "clarify"
    assert chat.say("you know, the other one")["kind"] == "handover"


def test_unanswerable_information_question_hands_over_instead_of_guessing(practice: Api) -> None:
    out = Chat(practice, PATIENT).say("what are your opening hours on Saturday?")
    assert out["kind"] == "handover" and "won't guess" in out["text"]


def test_session_memory_is_private_and_deletable(practice: Api) -> None:
    chat = Chat(practice, PATIENT)
    chat.say("I'd like to book an appointment")
    other = practice.login(PATIENT2, "riverside")
    # Another user's session id silently starts a fresh session.
    r = practice.client.post(
        "/api/v1/reception/message",
        json={"text": "nurse", "session_id": chat.session_id},
        headers=other,
    )
    assert r.json()["session_id"] != chat.session_id
    gone = practice.client.delete(f"/api/v1/reception/sessions/{chat.session_id}", headers=other)
    assert gone.status_code == 404
    gone = practice.client.delete(
        f"/api/v1/reception/sessions/{chat.session_id}", headers=chat.headers
    )
    assert gone.status_code == 204


def test_metrics_come_from_stored_events_only(practice: Api) -> None:
    staff = practice.login(RECEPTION, "riverside")
    empty = practice.client.get("/api/v1/reception/metrics", headers=staff).json()
    assert empty["messages"] == 0 and empty["handover_rate"] is None
    chat = Chat(practice, PATIENT)
    chat.say("hello")
    chat.say("I have chest pain")
    m = practice.client.get("/api/v1/reception/metrics", headers=staff).json()
    assert m["messages"] == 2 and m["by_safety_level"]["emergency"] == 1
    assert m["handover_rate"] == 0.5
    with practice.session() as db:
        assert db.scalar(select(func.count()).select_from(ReceptionEvent)) == 2
    patient = practice.login(PATIENT, "riverside")
    assert practice.client.get("/api/v1/reception/metrics", headers=patient).status_code == 403


def test_existing_chat_endpoint_still_works(practice: Api) -> None:
    r = practice.client.post(
        "/api/v1/chat/query",
        json={"question": "What is the travel policy?"},
        headers=practice.login("reader@demo.local", "quillmoor"),
    )
    assert r.status_code == 200
