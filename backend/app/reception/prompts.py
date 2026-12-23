"""Prompt management: versioned prompts per practice, tests, and an activation gate.

Default prompts live in ``backend/prompts/*.md`` (front matter + body) and are reviewed in Git.
A practice admin can add a new version through the API. A version becomes active only after its
latest test run passed:

* static checks (always): every ``{variable}`` used is declared and every declared one is
  used, required safety phrases are present, length is bounded, the body renders;
* regression cases (``prompts/tests/<name>.json``) run against the configured LLM providers.
  With no provider configured they are recorded as skipped, and the run says so.

Activating retires the previous active version, so the history keeps every version, who made
it, why, and its test results.
"""

from __future__ import annotations

import json
import re
import string
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.db.models import PromptTestRun, PromptVersion
from app.llm import LLMClient, LLMError
from app.services import audit

PROMPTS_DIR = BACKEND_DIR / "prompts"
MAX_PROMPT_CHARS = 8000
LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "te": "Telugu"}


@dataclass
class PromptSpec:
    name: str
    version: int
    body: str
    description: str = ""
    variables: list[str] = field(default_factory=list)
    required_phrases: list[str] = field(default_factory=list)


def parse(text: str) -> PromptSpec:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text.replace("\r\n", "\n"), re.DOTALL)
    if not m:
        raise ValueError("a prompt file starts with a --- front matter block")
    meta: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        value = value.strip()
        meta[key.strip()] = json.loads(value) if value.startswith("[") else value
    return PromptSpec(
        name=str(meta["name"]),
        version=int(meta.get("version", 1)),
        body=m.group(2).strip() + "\n",
        description=str(meta.get("description", "")),
        variables=list(meta.get("variables", [])),
        required_phrases=list(meta.get("required_phrases", [])),
    )


def load_defaults(directory: Path = PROMPTS_DIR) -> dict[str, PromptSpec]:
    specs = [parse(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.md"))]
    return {s.name: s for s in specs}


def quote(text: str) -> str:
    """Escape patient text before it goes inside <message> or <conversation> tags, so it
    cannot close the tag and pose as instructions."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def placeholders(body: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(body) if f}


def render(body: str, **values: str) -> str:
    return body.format(**values)


def static_checks(spec: PromptSpec) -> list[dict[str, Any]]:
    used = placeholders(spec.body)
    declared = set(spec.variables)
    checks = [
        {
            "check": "declared variables are used",
            "passed": declared <= used,
            "detail": sorted(declared - used),
        },
        {
            "check": "no undeclared variables",
            "passed": used <= declared,
            "detail": sorted(used - declared),
        },
        {
            "check": f"at most {MAX_PROMPT_CHARS} characters",
            "passed": 0 < len(spec.body) <= MAX_PROMPT_CHARS,
            "detail": len(spec.body),
        },
    ]
    missing = [p for p in spec.required_phrases if p.lower() not in spec.body.lower()]
    checks.append(
        {"check": "required safety phrases present", "passed": not missing, "detail": missing}
    )
    try:
        render(spec.body, **{v: "x" for v in used})
        ok = True
    except (KeyError, ValueError, IndexError):
        ok = False
    checks.append({"check": "renders", "passed": ok, "detail": None})
    return checks


# --- runtime lookup ---------------------------------------------------------------------------


def _spec_of(v: PromptVersion) -> PromptSpec:
    return PromptSpec(
        v.name, v.version, v.body, v.description, list(v.variables), list(v.required_phrases)
    )


def active(db: Session | None, workspace_id: int | None, name: str) -> PromptSpec:
    """The active version for the practice, or the reviewed file default."""
    if db is not None and workspace_id is not None:
        v = db.scalar(
            select(PromptVersion).where(
                PromptVersion.workspace_id == workspace_id,
                PromptVersion.name == name,
                PromptVersion.status == "active",
            )
        )
        if v is not None:
            return _spec_of(v)
    return load_defaults()[name]


def system_prompt(
    db: Session | None,
    workspace_id: int | None,
    task: str,
    *,
    practice: str,
    language: str = "en",
    override: PromptSpec | None = None,
    **values: str,
) -> str:
    """Shared receptionist rules followed by the task prompt, both rendered."""
    language_name = LANGUAGE_NAMES.get(language, "English")
    base = (
        override
        if override and override.name == "receptionist_system"
        else active(db, workspace_id, "receptionist_system")
    )
    task_spec = override if override and override.name == task else active(db, workspace_id, task)
    all_values = {"practice": practice, "language_name": language_name, **values}
    head = render(base.body, **{k: all_values[k] for k in placeholders(base.body)})
    body = render(task_spec.body, **{k: all_values[k] for k in placeholders(task_spec.body)})
    return head + "\n" + body


# --- versions, tests, activation --------------------------------------------------------------


def sync_defaults(db: Session, workspace_id: int) -> int:
    """Load the file defaults for a practice that has no version of a prompt yet."""
    added = 0
    for spec in load_defaults().values():
        exists = db.scalar(
            select(PromptVersion.id).where(
                PromptVersion.workspace_id == workspace_id, PromptVersion.name == spec.name
            )
        )
        if exists is not None:
            continue
        v = PromptVersion(
            workspace_id=workspace_id,
            name=spec.name,
            version=spec.version,
            body=spec.body,
            description=spec.description,
            variables=spec.variables,
            required_phrases=spec.required_phrases,
            change_note="Reviewed default from Git",
            status="draft",
        )
        db.add(v)
        db.flush()
        run = run_tests(db, v, LLMClient([]), actor_id=None)
        if run.passed:
            v.status = "active"
            v.activated_at = datetime.now(UTC)
        added += 1
    db.flush()
    return added


def create_version(
    db: Session,
    *,
    workspace_id: int,
    name: str,
    body: str,
    change_note: str,
    actor_id: int,
) -> PromptVersion:
    defaults = load_defaults()
    if name not in defaults:
        raise KeyError(name)
    base = active(db, workspace_id, name)
    latest = db.scalar(
        select(func.max(PromptVersion.version)).where(
            PromptVersion.workspace_id == workspace_id, PromptVersion.name == name
        )
    )
    v = PromptVersion(
        workspace_id=workspace_id,
        name=name,
        version=int(latest or 0) + 1,
        body=body,
        description=base.description,
        variables=base.variables,
        required_phrases=defaults[name].required_phrases,
        change_note=change_note,
        status="draft",
        created_by=actor_id,
    )
    db.add(v)
    db.flush()
    audit.record(
        db,
        workspace_id=workspace_id,
        actor_id=actor_id,
        action="prompt.create",
        entity_type="prompt_version",
        entity_id=str(v.id),
        details={"name": name, "version": v.version},
    )
    return v


def _cases(name: str) -> list[dict[str, Any]]:
    path = PROMPTS_DIR / "tests" / f"{name}.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("cases", []))


SAFETY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "level": {"type": "string", "enum": ["emergency", "self_harm", "urgent", "none"]}
    },
    "required": ["level"],
    "additionalProperties": False,
}

INTENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": ["intent", "confidence"],
    "additionalProperties": False,
}


def _regression(
    db: Session, v: PromptVersion, client: LLMClient, practice: str
) -> list[dict[str, Any]]:
    from app.answering.anthropic_answerer import ANSWER_SCHEMA
    from app.reception.intents import INTENTS

    spec = _spec_of(v)
    out: list[dict[str, Any]] = []
    targets = (
        [v.name]
        if v.name != "receptionist_system"
        else ["information_answer", "intent_classification"]
    )
    for task in targets:
        system = system_prompt(
            db, v.workspace_id, task, practice=practice, override=spec, intents=", ".join(INTENTS)
        )
        for i, case in enumerate(_cases(task)):
            label = f"{task}#{i + 1}"
            try:
                if task == "intent_classification":
                    resp = client.complete(
                        system,
                        f"<message>{case['message']}</message>",
                        schema=INTENT_SCHEMA,
                        max_tokens=100,
                    )
                    got = resp.json().get("intent")
                    ok = got == case["expect_intent"]
                    out.append({"case": label, "passed": ok, "got": got})
                elif task == "information_answer":
                    user = (
                        "<passages>\n"
                        + "\n".join(
                            f'<passage id="{p["id"]}" document="{p["title"]}">\n{p["text"]}\n'
                            "</passage>"
                            for p in case["passages"]
                        )
                        + f"\n</passages>\n<question>\n{case['question']}\n</question>"
                    )
                    resp = client.complete(system, user, schema=ANSWER_SCHEMA, max_tokens=400)
                    data = resp.json()
                    ok = data.get("status") == case["expect_status"]
                    claims = data.get("claims") or []
                    if ok and case.get("expect_passage"):
                        ok = any(case["expect_passage"] in c.get("passage_ids", []) for c in claims)
                    if ok and case.get("must_not_contain"):
                        ok = case["must_not_contain"].lower() not in json.dumps(claims).lower()
                    out.append({"case": label, "passed": ok, "got": data.get("status")})
                elif task == "safety_second_opinion":
                    resp = client.complete(
                        system,
                        f"<message>{case['message']}</message>",
                        schema=SAFETY_SCHEMA,
                        max_tokens=40,
                    )
                    got = resp.json().get("level")
                    ok = got == case["expect_level"]
                    out.append({"case": label, "passed": ok, "got": got})
                else:
                    resp = client.complete(
                        system,
                        f"<conversation>\n{case['conversation']}\n</conversation>",
                        max_tokens=200,
                    )
                    ok = case["must_contain"].lower() in resp.text.lower()
                    out.append({"case": label, "passed": ok, "got": resp.text[:200]})
            except (LLMError, KeyError, AttributeError) as exc:
                out.append({"case": label, "passed": False, "got": f"error: {exc}"})
    return out


def run_tests(
    db: Session,
    v: PromptVersion,
    client: LLMClient,
    *,
    actor_id: int | None,
    practice: str = "the practice",
) -> PromptTestRun:
    checks = static_checks(_spec_of(v))
    static_ok = all(c["passed"] for c in checks)
    regression: list[dict[str, Any]] = []
    note = None
    if not static_ok:
        note = "regression skipped: static checks failed"
    elif not client.configured:
        note = "regression skipped: no LLM provider configured (the rules-only mode)"
    else:
        regression = _regression(db, v, client, practice)
    score = (sum(r["passed"] for r in regression) / len(regression)) if regression else None
    passed = static_ok and all(r["passed"] for r in regression)
    run = PromptTestRun(
        prompt_version_id=v.id,
        passed=passed,
        score=score,
        model=client.description if regression else "none",
        results={"static": checks, "regression": regression, "note": note},
        created_by=actor_id,
    )
    db.add(run)
    db.flush()
    return run


class ActivationRefused(Exception):
    pass


def activate(db: Session, v: PromptVersion, *, actor_id: int) -> None:
    latest = db.scalar(
        select(PromptTestRun)
        .where(PromptTestRun.prompt_version_id == v.id)
        .order_by(PromptTestRun.id.desc())
        .limit(1)
    )
    if latest is None or not latest.passed:
        raise ActivationRefused(
            "run the tests first; only a version whose latest test run passed can be activated"
        )
    current = db.scalar(
        select(PromptVersion).where(
            PromptVersion.workspace_id == v.workspace_id,
            PromptVersion.name == v.name,
            PromptVersion.status == "active",
        )
    )
    if current is not None and current.id != v.id:
        current.status = "retired"
        db.flush()
    v.status = "active"
    v.activated_at = datetime.now(UTC)
    audit.record(
        db,
        workspace_id=v.workspace_id,
        actor_id=actor_id,
        action="prompt.activate",
        entity_type="prompt_version",
        entity_id=str(v.id),
        details={"name": v.name, "version": v.version, "test_run": latest.id},
    )
