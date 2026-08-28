"""Tests for ai/planner/conversation_context.py."""
from ai.planner.conversation_context import ConversationContext, ConversationTurn


def _turn(q="q", success=True):
    return ConversationTurn(question=q, sql="SELECT 1", tables_used=["orders"],
                             result_summary="1 row returned", row_count=1, success=success)


def test_empty_context_reports_empty():
    ctx = ConversationContext()
    assert ctx.is_empty
    assert ctx.to_prompt_text() == ""


def test_add_turn_appends():
    ctx = ConversationContext()
    ctx.add_turn(_turn("first question"))
    assert not ctx.is_empty
    assert len(ctx.turns) == 1
    assert ctx.turns[0].question == "first question"


def test_max_turns_enforced_fifo():
    ctx = ConversationContext(max_turns=2)
    ctx.add_turn(_turn("q1"))
    ctx.add_turn(_turn("q2"))
    ctx.add_turn(_turn("q3"))
    assert len(ctx.turns) == 2
    assert [t.question for t in ctx.turns] == ["q2", "q3"]


def test_last_successful_turn_skips_failures():
    ctx = ConversationContext()
    ctx.add_turn(_turn("q1", success=True))
    ctx.add_turn(_turn("q2", success=False))
    last = ctx.last_successful_turn()
    assert last.question == "q1"


def test_last_successful_turn_none_when_all_failed():
    ctx = ConversationContext()
    ctx.add_turn(_turn("q1", success=False))
    assert ctx.last_successful_turn() is None


def test_to_prompt_text_includes_all_turns():
    ctx = ConversationContext()
    ctx.add_turn(_turn("first"))
    ctx.add_turn(_turn("second"))
    text = ctx.to_prompt_text()
    assert "first" in text and "second" in text


def test_clear_empties_context():
    ctx = ConversationContext()
    ctx.add_turn(_turn())
    ctx.clear()
    assert ctx.is_empty
