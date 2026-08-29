"""Tests for ai/planner/multi_step.py."""
import json

from ai.planner.multi_step import plan_sub_questions
from tests.fakes import FakeLLMClient, AlwaysFailsLLMClient


def test_plan_sub_questions_parses_list():
    llm = FakeLLMClient()
    llm.queue_json({"sub_questions": [
        "Which regions had declining revenue this year?",
        "Which product categories contributed most to that decline?",
    ]})
    plan = plan_sub_questions("Which regions declined and why?", llm)
    assert len(plan.sub_questions) == 2
    assert not plan.is_empty


def test_plan_sub_questions_falls_back_to_single_step_on_llm_failure():
    llm = AlwaysFailsLLMClient()
    plan = plan_sub_questions("some complex question", llm)
    assert plan.sub_questions == ["some complex question"]
    assert not plan.is_empty


def test_plan_sub_questions_falls_back_when_empty_list_returned():
    llm = FakeLLMClient()
    llm.queue_json({"sub_questions": []})
    plan = plan_sub_questions("question", llm)
    assert plan.sub_questions == ["question"]


def test_plan_sub_questions_strips_blank_entries():
    llm = FakeLLMClient()
    llm.queue_json({"sub_questions": ["real question", "  ", ""]})
    plan = plan_sub_questions("q", llm)
    assert plan.sub_questions == ["real question"]


def test_plan_sub_questions_preserves_original_question():
    llm = FakeLLMClient()
    llm.queue_json({"sub_questions": ["a", "b"]})
    plan = plan_sub_questions("the original complex question", llm)
    assert plan.original_question == "the original complex question"
