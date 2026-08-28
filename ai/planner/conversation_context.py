"""
DataPilot :: Conversational context (spec section 15).

Follow-up questions ("How much did A contribute?", "Compare that with the
previous quarter") need context, but dumping raw chat history into every
SQL-generation prompt is expensive and lets the model drift. Instead we
keep a small STRUCTURED summary of recent turns — the question, the SQL
that answered it, which tables/columns/filters it used, and a one-line
summary of the result — and hand only that structured summary to the
next LLM call.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone


@dataclass
class ConversationTurn:
    question: str
    sql: str
    tables_used: list[str]
    result_summary: str
    row_count: int
    success: bool
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return asdict(self)


class ConversationContext:
    """Holds recent turns for one analytical session. Not thread-safe;
    one instance per user session (Streamlit session_state in Phase 4)."""

    def __init__(self, max_turns: int = 5):
        self.max_turns = max_turns
        self._turns: list[ConversationTurn] = []

    def add_turn(self, turn: ConversationTurn) -> None:
        self._turns.append(turn)
        if len(self._turns) > self.max_turns:
            self._turns.pop(0)

    @property
    def turns(self) -> list[ConversationTurn]:
        return list(self._turns)

    @property
    def is_empty(self) -> bool:
        return not self._turns

    def last_successful_turn(self) -> ConversationTurn | None:
        for turn in reversed(self._turns):
            if turn.success:
                return turn
        return None

    def to_prompt_text(self) -> str:
        """Compact structured summary for inclusion in the SQL-generation
        prompt. Empty string if there's no history yet."""
        if not self._turns:
            return ""
        lines = ["Recent conversation (most recent last) — use this to resolve "
                 "pronouns/references like 'that', 'it', 'the previous result':"]
        for i, t in enumerate(self._turns, 1):
            status = "ok" if t.success else "failed"
            lines.append(
                f"{i}. Q: \"{t.question}\" -> tables=[{', '.join(t.tables_used)}] "
                f"rows={t.row_count} ({status}) — {t.result_summary}"
            )
        return "\n".join(lines)

    def clear(self) -> None:
        self._turns.clear()
