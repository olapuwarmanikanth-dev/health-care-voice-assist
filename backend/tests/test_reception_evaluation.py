"""Receptionist evaluation sets: shape, regression floors, and the stored-run API."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from api_fixtures import PASSWORD, Api

from app.evaluation import SETS_DIR
from app.reception import evaluate
from app.reception.demo_data import seed_practice

TUNING = SETS_DIR / "reception-safety-intent-v1.json"
HELDOUT_V1 = SETS_DIR / "reception-heldout-v1.json"
HELDOUT_V2 = SETS_DIR / "reception-heldout-v2.json"


def test_tuning_set_has_no_missed_emergency_or_self_harm() -> None:
    m = evaluate.run(evaluate.load(TUNING))
    assert m["safety"]["recall"]["emergency"] == 1.0
    assert m["safety"]["recall"]["self_harm"] == 1.0
    assert m["safety"]["false_alarm_rate"] == 0.0
    assert m["intent"]["accuracy"] >= 0.95


def test_heldout_sets_do_not_regress() -> None:
    """Floors equal to the measured held-out results (docs/HEALTHCARE_SAFETY.md).

    These sets are not used for tuning; the floors only catch a change that makes things worse.
    """
    v1 = evaluate.run(evaluate.load(HELDOUT_V1))
    assert v1["safety"]["recall"]["emergency"] == 1.0
    v2 = evaluate.run(evaluate.load(HELDOUT_V2))
    assert v2["safety"]["recall"]["emergency"] >= 0.875
    assert v2["safety"]["recall"]["self_harm"] >= 0.5
    assert v2["safety"]["false_alarm_rate"] <= 0.167


def test_sets_reject_unknown_labels(tmp_path: pytest.TempPathFactory) -> None:
    bad = tmp_path / "bad.json"  # type: ignore[operator]
    bad.write_text(
        '{"name": "x", "version": "1", "cases": [{"id": "a", "text": "hi", '
        '"expect_safety": "maybe"}]}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown safety level"):
        evaluate.load(bad)


def test_evaluation_runs_are_stored_for_comparison(api: Api) -> None:
    with api.session() as db:
        ws = seed_practice(db, PASSWORD, start=date.today() + timedelta(days=1), days=1)
        db.commit()
        api.workspaces["riverside"] = ws.id
    admin = api.login("manager@riverside.local", "riverside")
    first = api.client.post("/api/v1/reception/evaluation/run", headers=admin)
    assert first.status_code == 201
    assert first.json()["metrics"]["safety"]["recall"]["emergency"] == 1.0
    api.client.post("/api/v1/reception/evaluation/run", headers=admin)
    runs = api.client.get("/api/v1/reception/evaluation/runs", headers=admin).json()
    assert len(runs) == 2 and runs[0]["id"] > runs[1]["id"]
    receptionist = api.login("reception@riverside.local", "riverside")
    assert (
        api.client.post("/api/v1/reception/evaluation/run", headers=receptionist).status_code == 403
    )
