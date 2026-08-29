"""
DataPilot :: Multi-step analysis (spec section 11).

For questions that can't be answered by a single SQL query (e.g. "Which
regions had declining revenue this year, and which product categories
contributed most to that decline?"), decompose into an ordered list of
simpler sub-questions, each of which IS answerable by the normal single-
query pipeline (ai/query_engine.py::answer_question).

Kept deliberately simple: a single LLM call producing an ordered list of
sub-questions, each self-contained (no pronoun references to other sub-
questions, since they're executed independently). The orchestrator
(analytics/analysis_engine.py) runs each sub-question through the normal
pipeline and combines the results — the decomposition step itself does
no analysis or computation.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ai.llm_client import LLMClient, LLMError
from config.logging_config import get_logger

log = get_logger(__name__)

_SYSTEM_PROMPT = """You are the multi-step planning component of DataPilot, an AI data \
analyst for a Northwind-style sales database.

The user's question requires combining results from more than one independent analytical \
query to answer fully. Break it into 2-4 self-contained sub-questions. Each sub-question \
must be answerable on its own with a single SQL query — it must NOT reference "it", "that", \
or any other sub-question; restate any needed context explicitly.

Respond with a JSON object: {"sub_questions": ["...", "...", ...]}

Keep the list as short as correctness allows — do not over-decompose a question that only \
needs 2 steps into 4.
"""


@dataclass
class MultiStepPlan:
    original_question: str
    sub_questions: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.sub_questions


def plan_sub_questions(question: str, llm: LLMClient) -> MultiStepPlan:
    try:
        data = llm.complete_json(_SYSTEM_PROMPT, f'Question: "{question}"')
        sub_questions = [str(q).strip() for q in (data.get("sub_questions") or []) if str(q).strip()]
    except LLMError as exc:
        log.warning("Multi-step planning failed, falling back to single-step: %s", exc)
        sub_questions = []

    if not sub_questions:
        # Fallback: treat as a single step rather than failing the whole request.
        sub_questions = [question]

    return MultiStepPlan(original_question=question, sub_questions=sub_questions)
