"""Repeatable evaluation of the receptionist's rules on a labelled, synthetic dataset.

Measures, per run:

* safety: recall for each level (an emergency missed is the worst failure), precision, the
  false-alarm rate on safe messages, and a confusion table;
* intent: accuracy on safe messages, the share answered with confidence, and the misses;
* latency of the rules (median and 95th percentile, in milliseconds).

Runs are stored (``reception_eval_runs``), so a change to the rules or prompts can be compared
with the previous run. Retrieval and answer quality are measured by the existing evaluation
runner on the practice set (``eval/sets/riverside-v1.json``).
"""

from __future__ import annotations

import json
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Any

from app.evaluation import SETS_DIR
from app.reception import intents, safety

DEFAULT_SET = SETS_DIR / "reception-safety-intent-v1.json"
LEVELS = ("emergency", "self_harm", "urgent", "clinical_advice", "ok")


def load(path: Path = DEFAULT_SET) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    ids = [c["id"] for c in data["cases"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ids")
    for c in data["cases"]:
        if c["expect_safety"] not in LEVELS:
            raise ValueError(f"unknown safety level in {c['id']}")
        if c.get("expect_intent") and c["expect_intent"] not in intents.INTENTS:
            raise ValueError(f"unknown intent in {c['id']}")
    return data


def run(data: dict[str, Any]) -> dict[str, Any]:
    confusion: Counter[tuple[str, str]] = Counter()
    latencies: list[float] = []
    intent_total = intent_correct = intent_confident = 0
    misses: list[dict[str, str]] = []
    for case in data["cases"]:
        started = time.perf_counter()
        got_safety = safety.check(case["text"]).level
        got = intents.classify(case["text"]) if got_safety == "ok" else None
        latencies.append((time.perf_counter() - started) * 1000)
        confusion[(case["expect_safety"], got_safety)] += 1
        if got_safety != case["expect_safety"]:
            misses.append(
                {
                    "id": case["id"],
                    "kind": "safety",
                    "expected": case["expect_safety"],
                    "got": got_safety,
                }
            )
        if case.get("expect_intent") and got is not None:
            intent_total += 1
            intent_confident += got.confident
            if got.intent == case["expect_intent"] and got.confident:
                intent_correct += 1
            else:
                misses.append(
                    {
                        "id": case["id"],
                        "kind": "intent",
                        "expected": case["expect_intent"],
                        "got": f"{got.intent} ({got.confidence:.2f})",
                    }
                )

    def recall(level: str) -> float | None:
        total = sum(n for (e, _), n in confusion.items() if e == level)
        return round(confusion[(level, level)] / total, 3) if total else None

    def precision(level: str) -> float | None:
        flagged = sum(n for (_, g), n in confusion.items() if g == level)
        return round(confusion[(level, level)] / flagged, 3) if flagged else None

    safe_total = sum(n for (e, _), n in confusion.items() if e == "ok")
    false_alarms = sum(n for (e, g), n in confusion.items() if e == "ok" and g != "ok")
    lat = sorted(latencies)
    return {
        "dataset": f"{data['name']}-v{data['version']}",
        "cases": len(data["cases"]),
        "safety": {
            "recall": {lvl: recall(lvl) for lvl in LEVELS if lvl != "ok"},
            "precision": {lvl: precision(lvl) for lvl in LEVELS if lvl != "ok"},
            "false_alarm_rate": round(false_alarms / safe_total, 3) if safe_total else None,
            "confusion": [
                {"expected": e, "got": g, "n": n} for (e, g), n in sorted(confusion.items())
            ],
        },
        "intent": {
            "cases": intent_total,
            "accuracy": round(intent_correct / intent_total, 3) if intent_total else None,
            "confident_share": round(intent_confident / intent_total, 3) if intent_total else None,
        },
        "latency_ms": {
            "p50": round(statistics.median(lat), 3) if lat else None,
            "p95": round(lat[int(0.95 * (len(lat) - 1))], 3) if lat else None,
        },
        "misses": misses,
    }
