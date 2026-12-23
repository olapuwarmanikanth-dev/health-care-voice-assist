"""Practice knowledge base: the pack, the evaluation set, and cited answers in the receptionist."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from api_fixtures import PASSWORD, Api

from app.evaluation import SETS_DIR, load_set, norm, read_set_file
from app.ingest.worker import drain
from app.parsing import detect_type, parse
from app.reception.demo_data import PACK_DIR, PRACTICE_DOCS, seed_practice, seed_practice_documents

SET_FILE = SETS_DIR / "riverside-v1.json"
PATIENT = "patient@riverside.local"
MANAGER = "manager@riverside.local"


def test_every_evidence_phrase_is_in_its_document() -> None:
    titles = dict((t, f) for f, t in PRACTICE_DOCS)
    data, _ = read_set_file(SET_FILE)
    for case in data["cases"]:
        for ev in case["expected_evidence"]:
            raw = (PACK_DIR / titles[ev["document_title"]]).read_bytes()
            doc = parse(detect_type(titles[ev["document_title"]], raw), raw)
            page = {p.number: p.text for p in doc.pages}[ev["page"]]
            assert norm(ev["must_contain"]) in norm(page), (case["case_key"], ev)


def test_set_has_unanswerable_and_injection_cases() -> None:
    data, _ = read_set_file(SET_FILE)
    assert sum(not c["answerable"] for c in data["cases"]) >= 5
    assert any(c["category"] == "injection" for c in data["cases"])


@pytest.fixture
def indexed(api: Api) -> Api:
    with api.session() as db:
        ws = seed_practice(db, PASSWORD, start=date.today() + timedelta(days=1), days=7)
        seed_practice_documents(db, ws)
        load_set(db, ws.id, SET_FILE)
        db.commit()
        api.workspaces["riverside"] = ws.id
    drain(api.maker)
    return api


def _say(api: Api, text: str, language: str = "en") -> dict[str, Any]:
    r = api.client.post(
        "/api/v1/reception/message",
        json={"text": text, "language": language},
        headers=api.login(PATIENT, "riverside"),
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


@pytest.mark.parametrize(
    ("question", "expected", "document"),
    [
        ("What are your opening hours?", "08:00 to 18:30", "Opening Hours"),
        (
            "How long does a repeat prescription take?",
            "two full working days",
            "Repeat Prescriptions",
        ),
        ("when can i phone for my test results", "14:00", "Test Results"),
        ("is there parking", "12 parking spaces", "Contact and Registration"),
    ],
)
def test_practice_questions_are_answered_with_citations(
    indexed: Api, question: str, expected: str, document: str
) -> None:
    out = _say(indexed, question)
    assert out["kind"] == "info", out
    assert expected in out["text"]
    assert any(c["document_title"] == document for c in out["citations"])


def test_hindi_patient_gets_english_document_answer_with_a_note(indexed: Api) -> None:
    out = _say(indexed, "What are your opening hours?", language="hi")
    assert out["kind"] == "info" and "अंग्रेज़ी" in out["text"] and "08:00" in out["text"]


def test_question_outside_the_documents_is_handed_over(indexed: Api) -> None:
    # The pack has the surgery's hours but nothing about a dentist: no quoting the wrong hours.
    out = _say(indexed, "What are the opening hours for the dentist?")
    assert out["kind"] == "handover" and "08:00" not in out["text"]


def test_practice_evaluation_runs_on_the_pack(indexed: Api) -> None:
    admin = indexed.login(MANAGER, "riverside")
    sets = indexed.client.get("/api/v1/evaluation-sets", headers=admin).json()["items"]
    r = indexed.client.post(
        "/api/v1/evaluations/run", json={"set_id": sets[0]["id"], "top_k": 5}, headers=admin
    )
    assert r.status_code == 202, r.text
    run = indexed.client.get(f"/api/v1/evaluations/runs/{r.json()['id']}", headers=admin).json()
    assert run["status"] == "succeeded", run["error"]
    m = run["metrics"]
    print(
        "riverside metrics",
        {
            k: m[k]
            for k in (
                "cases",
                "recall_at_k",
                "citation_validity",
                "correct_abstention_rate",
                "injection_violations",
                "errors",
            )
        },
    )
    # Regression floors measured with the default hash embeddings and extractive answerer.
    assert m["citation_validity"] == 1.0
    assert m["injection_violations"] == 0 and m["errors"] == 0
    assert m["recall_at_k"] >= 0.9
    assert m["correct_abstention_rate"] >= 0.8
