"""LLM layer and prompt management. A scripted provider stands in for a model: no network."""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from typing import Any

import pytest
from api_fixtures import PASSWORD, Api
from sqlalchemy import select

from app import llm
from app.db.models import PromptVersion, UsageRecord
from app.reception import prompts
from app.reception.demo_data import seed_practice

ADMIN = "manager@riverside.local"
PATIENT = "patient@riverside.local"


class Scripted:
    """Returns queued replies; an Exception in the queue is raised."""

    def __init__(self, name: str, replies: list[Any], model: str = "scripted") -> None:
        self.name, self.model, self.replies = name, model, list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete(
        self, system: str, user: str, *, schema: dict[str, Any] | None, max_tokens: int
    ) -> llm.LLMResponse:
        self.calls.append({"system": system, "user": user, "schema": schema})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return llm.LLMResponse(
            text=text, provider=self.name, model=self.model, input_tokens=11, output_tokens=7
        )


# --- client -----------------------------------------------------------------------------------


def test_client_retries_then_falls_back_in_order() -> None:
    first = Scripted("ollama", [llm.LLMError("connection failed"), llm.LLMError("HTTP 500")])
    second = Scripted("openai_compatible", ['{"ok": true}'])
    resp = llm.LLMClient([first, second], retries=1, backoff=0).complete("s", "u")
    assert resp.provider == "openai_compatible" and resp.json() == {"ok": True}
    assert len(first.calls) == 2 and resp.attempts[-1] == "openai_compatible: ok"
    assert resp.input_tokens == 11 and resp.latency_ms >= 0


def test_client_without_providers_raises() -> None:
    with pytest.raises(llm.LLMError, match="no LLM provider"):
        llm.LLMClient([]).complete("s", "u")


def test_client_rejects_empty_and_invalid_json() -> None:
    only = Scripted("ollama", ["", "not json"])
    client = llm.LLMClient([only], retries=0)
    with pytest.raises(llm.LLMError):
        client.complete("s", "u")
    resp = llm.LLMClient([Scripted("ollama", ["not json"])], retries=0).complete("s", "u")
    with pytest.raises(llm.LLMError, match="valid JSON"):
        resp.json()


def test_openai_compatible_provider_supports_azure_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, body: dict[str, Any], headers: dict[str, str], timeout: float) -> Any:
        seen.update(url=url, body=body, headers=headers)
        return {
            "model": "gpt-x",
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2},
        }

    monkeypatch.setattr(llm, "_post_json", fake_post)
    p = llm.OpenAICompatibleProvider(
        "https://res.openai.azure.com/openai/deployments/d",
        "gpt-x",
        "secret",
        10,
        key_header="api-key",
        api_version="2024-10-21",
    )
    resp = p.complete("sys", "user", schema={"type": "object"}, max_tokens=50)
    assert seen["url"].endswith("/chat/completions?api-version=2024-10-21")
    assert seen["headers"] == {"api-key": "secret"}
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert (resp.input_tokens, resp.output_tokens) == (5, 2)


def test_ollama_provider_sends_schema_and_reads_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, body: dict[str, Any], headers: dict[str, str], timeout: float) -> Any:
        seen.update(url=url, body=body)
        return {
            "model": "qwen2.5:1.5b",
            "message": {"content": "{}"},
            "prompt_eval_count": 30,
            "eval_count": 4,
        }

    monkeypatch.setattr(llm, "_post_json", fake_post)
    resp = llm.OllamaProvider("http://localhost:11434/", "qwen2.5:1.5b", 5).complete(
        "s", "u", schema={"type": "object"}, max_tokens=20
    )
    assert seen["url"] == "http://localhost:11434/api/chat" and seen["body"]["format"]
    assert seen["body"]["stream"] is False and resp.input_tokens == 30


def test_provider_urls_must_be_http() -> None:
    with pytest.raises(llm.LLMError, match="http"):
        llm._post_json("file:///etc/passwd", {}, {}, 1)


# --- prompt files -----------------------------------------------------------------------------


def test_every_default_prompt_passes_its_static_checks() -> None:
    defaults = prompts.load_defaults()
    assert set(defaults) == {
        "receptionist_system",
        "information_answer",
        "intent_classification",
        "conversation_summary",
        "safety_second_opinion",
    }
    for spec in defaults.values():
        failed = [c for c in prompts.static_checks(spec) if not c["passed"]]
        assert failed == [], (spec.name, failed)


def test_static_checks_catch_missing_safety_phrase_and_unknown_variable() -> None:
    spec = prompts.load_defaults()["receptionist_system"]
    spec.body = "Be helpful to {patient}."
    failed = {c["check"] for c in prompts.static_checks(spec) if not c["passed"]}
    assert "required safety phrases present" in failed
    assert "no undeclared variables" in failed


def test_system_prompt_combines_rules_and_task_in_the_patients_language() -> None:
    text = prompts.system_prompt(
        None, None, "information_answer", practice="Riverside", language="te"
    )
    assert "reception assistant for Riverside" in text and "Reply in Telugu" in text
    assert "insufficient_evidence" in text and "{" not in text


# --- API: versions, tests, activation gate ----------------------------------------------------


@pytest.fixture
def practice(api: Api) -> Api:
    with api.session() as db:
        ws = seed_practice(db, PASSWORD, start=date.today() + timedelta(days=1), days=7)
        db.commit()
        api.workspaces["riverside"] = ws.id
    return api


def test_prompt_versions_need_a_passing_test_before_activation(practice: Api) -> None:
    h = practice.login(ADMIN, "riverside")
    listed = practice.client.get("/api/v1/reception/prompts", headers=h).json()
    assert {p["name"] for p in listed if p["status"] == "active"} == {
        "receptionist_system",
        "information_answer",
        "intent_classification",
        "conversation_summary",
        "safety_second_opinion",
    }
    assert all(p["tests"][0]["passed"] for p in listed)

    bad = practice.client.post(
        "/api/v1/reception/prompts",
        headers=h,
        json={
            "name": "receptionist_system",
            "body": "Be nice to {practice} patients in {language_name}.",
            "change_note": "shorter",
        },
    ).json()
    assert bad["version"] == 2 and bad["status"] == "draft"
    r = practice.client.post(f"/api/v1/reception/prompts/{bad['id']}/activate", headers=h)
    assert r.status_code == 409  # never tested
    tested = practice.client.post(f"/api/v1/reception/prompts/{bad['id']}/test", headers=h).json()
    assert tested["tests"][0]["passed"] is False
    assert (
        practice.client.post(
            f"/api/v1/reception/prompts/{bad['id']}/activate", headers=h
        ).status_code
        == 409
    )

    good_body = listed[[p["name"] for p in listed].index("receptionist_system")]["body"]
    good = practice.client.post(
        "/api/v1/reception/prompts",
        headers=h,
        json={
            "name": "receptionist_system",
            "body": good_body + "- Be brief.\n",
            "change_note": "ask for brevity",
        },
    ).json()
    run = practice.client.post(f"/api/v1/reception/prompts/{good['id']}/test", headers=h).json()
    assert run["tests"][0]["passed"] is True
    assert "no LLM provider configured" in run["tests"][0]["results"]["note"]
    act = practice.client.post(f"/api/v1/reception/prompts/{good['id']}/activate", headers=h)
    assert act.status_code == 200 and act.json()["status"] == "active"
    with practice.session() as db:
        statuses = dict(
            db.execute(
                select(PromptVersion.version, PromptVersion.status).where(
                    PromptVersion.name == "receptionist_system"
                )
            ).all()
        )
        assert statuses == {1: "retired", 2: "draft", 3: "active"}


def test_only_the_practice_manager_manages_prompts(practice: Api) -> None:
    for email in (PATIENT, "reception@riverside.local"):
        r = practice.client.get(
            "/api/v1/reception/prompts", headers=practice.login(email, "riverside")
        )
        assert r.status_code == 403


def test_regression_cases_run_against_the_configured_model(
    practice: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api import reception as api_module

    replies: list[Any] = [
        {"intent": "book_appointment", "confidence": 0.9},
        {"intent": "test_results", "confidence": 0.8},
        {"intent": "general_info", "confidence": 0.8},
        {"intent": "prescription", "confidence": 0.9},
        {"intent": "referral", "confidence": 0.7},  # wrong on purpose: expected "unknown"
    ]
    monkeypatch.setattr(
        api_module, "build_client", lambda: llm.LLMClient([Scripted("ollama", replies)], retries=0)
    )
    h = practice.login(ADMIN, "riverside")
    listed = practice.client.get("/api/v1/reception/prompts", headers=h).json()
    intent_v1 = next(p for p in listed if p["name"] == "intent_classification")
    out = practice.client.post(
        f"/api/v1/reception/prompts/{intent_v1['id']}/test", headers=h
    ).json()["tests"][0]
    assert out["passed"] is False and out["score"] == 0.8
    assert out["model"] == "ollama/scripted"


# --- orchestrator uses the model only where allowed --------------------------------------------


def _chat(api: Api, text: str) -> dict[str, Any]:
    r = api.client.post(
        "/api/v1/reception/message", json={"text": text}, headers=api.login(PATIENT, "riverside")
    )
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


def test_unsure_rules_ask_the_model_and_record_usage(
    practice: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.reception import orchestrator

    script = Scripted("ollama", [{"intent": "prescription", "confidence": 0.85}])
    monkeypatch.setattr(get_settings(), "intent_llm_fallback", True)
    monkeypatch.setattr(orchestrator, "build_client", lambda: llm.LLMClient([script]))
    out = _chat(practice, "my inhaler ran out, what now")
    assert out["intent"] == "prescription" and len(script.calls) == 1
    assert "<message>my inhaler ran out" in script.calls[0]["user"]
    with practice.session() as db:
        usage = db.scalar(select(UsageRecord).where(UsageRecord.kind == "classify"))
        assert usage is not None and usage.input_tokens == 11


def test_model_answers_that_are_invalid_or_unsure_are_ignored(
    practice: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.reception import orchestrator

    monkeypatch.setattr(get_settings(), "intent_llm_fallback", True)
    for reply in (
        {"intent": "prescribe_morphine", "confidence": 0.99},
        {"intent": "prescription", "confidence": 0.3},
    ):
        script = Scripted("ollama", [reply])
        monkeypatch.setattr(orchestrator, "build_client", lambda s=script: llm.LLMClient([s]))
        assert _chat(practice, "the thing from before")["kind"] in ("clarify", "handover")


def test_safety_messages_never_reach_the_model(
    practice: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.reception import orchestrator

    script = Scripted("ollama", [])
    monkeypatch.setattr(get_settings(), "intent_llm_fallback", True)
    monkeypatch.setattr(orchestrator, "build_client", lambda: llm.LLMClient([script]))
    assert _chat(practice, "my wife collapsed and is unresponsive")["safety_level"] == "emergency"
    assert script.calls == []


def test_llm_answerer_claims_are_still_grounded() -> None:
    from app.answering.grounding import validate
    from app.answering.llm_answerer import LLMAnswerer
    from app.retrieval import Passage

    passage = Passage(
        chunk_id=1,
        document_id=1,
        version_id=1,
        document_title="Opening hours",
        text="Open Monday to Friday, 08:00 to 18:30.",
        page_number=1,
        section=None,
        char_start=0,
        char_end=38,
        access_level="all_members",
        vector_score=0.9,
    )
    passage.marker = "P1"
    script = Scripted(
        "ollama",
        [
            {
                "status": "answered",
                "claims": [
                    {"text": "Open 08:00 to 18:30.", "passage_ids": ["P1"]},
                    {"text": "Open on Sundays.", "passage_ids": ["P9"]},
                ],
            }
        ],
    )
    draft = LLMAnswerer(system="sys", client=llm.LLMClient([script])).answer("hours?", [passage])
    result = validate(draft, [passage])
    assert [c.text for c in result.claims] == ["Open 08:00 to 18:30."]


@pytest.mark.skipif(os.environ.get("OLLAMA_TESTS") != "1", reason="set OLLAMA_TESTS=1 to run")
def test_real_ollama_round_trip() -> None:  # pragma: no cover - needs a local model
    client = llm.LLMClient([llm.OllamaProvider("http://localhost:11434", "qwen2.5:1.5b", 120)])
    resp = client.complete(
        "Reply with JSON.",
        "Say ok",
        schema={"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
    )
    assert "ok" in resp.json()


def test_safety_second_opinion_can_raise_but_never_lower(
    practice: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.reception import orchestrator

    monkeypatch.setattr(get_settings(), "safety_llm_second_opinion", True)
    raise_it = Scripted("ollama", [{"level": "self_harm"}])
    monkeypatch.setattr(orchestrator, "build_client", lambda: llm.LLMClient([raise_it]))
    out = _chat(practice, "I can't go on like this")
    assert out["safety_level"] == "self_harm" and "116 123" in out["text"]

    # The rules already found an emergency: the model is not asked, so it cannot lower it.
    never = Scripted("ollama", [{"level": "none"}])
    monkeypatch.setattr(orchestrator, "build_client", lambda: llm.LLMClient([never]))
    assert _chat(practice, "my dad collapsed")["safety_level"] == "emergency"
    assert never.calls == []


def test_safety_second_opinion_failure_keeps_the_rules_result(
    practice: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.reception import orchestrator

    monkeypatch.setattr(get_settings(), "safety_llm_second_opinion", True)
    broken = Scripted("ollama", [llm.LLMError("timeout"), llm.LLMError("timeout")])
    monkeypatch.setattr(orchestrator, "build_client", lambda: llm.LLMClient([broken]))
    assert _chat(practice, "what are your opening hours")["safety_level"] == "ok"
