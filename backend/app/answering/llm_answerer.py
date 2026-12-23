"""Answerer backed by the provider-independent LLM client (``ANSWER_PROVIDER=llm``).

Same contract as the other answerers: claims that cite passage ids, checked afterwards by the
grounding validator, so an unsupported claim is dropped whatever the model wrote.
"""

from __future__ import annotations

import json

from app.answering import AnswerError, Draft, DraftClaim
from app.answering.anthropic_answerer import ANSWER_SCHEMA, render_user_message
from app.core.config import get_settings
from app.llm import LLMClient, LLMError, build_client
from app.retrieval import Passage


class LLMAnswerer:
    provider = "llm"

    def __init__(self, system: str | None = None, client: LLMClient | None = None) -> None:
        from app.reception.prompts import system_prompt

        self._client = client or build_client()
        self.model = self._client.description
        self._system = system or system_prompt(
            None, None, "information_answer", practice="the organisation"
        )

    def answer(self, question: str, passages: list[Passage]) -> Draft:
        try:
            resp = self._client.complete(
                self._system,
                render_user_message(question, passages),
                schema=ANSWER_SCHEMA,
                max_tokens=get_settings().llm_max_tokens,
            )
            data = resp.json()
            status = data["status"]
            claims = [
                DraftClaim(text=str(c["text"]), passage_ids=[str(x) for x in c["passage_ids"]])
                for c in data.get("claims") or []
            ]
        except LLMError as exc:
            raise AnswerError(str(exc)) from None
        except (KeyError, TypeError, json.JSONDecodeError):
            raise AnswerError("the answer does not match the schema") from None
        if status not in ("answered", "insufficient_evidence"):
            raise AnswerError("the answer does not match the schema")
        return Draft(
            status=status,
            claims=claims if status == "answered" else [],
            provider=resp.provider,
            model=resp.model,
            input_tokens=resp.input_tokens,
            output_tokens=resp.output_tokens,
        )
