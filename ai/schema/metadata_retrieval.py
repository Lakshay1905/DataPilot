"""
DataPilot :: Metadata retrieval (spec section 6).

Given a natural-language question, return only the schema metadata that's
actually relevant, instead of handing the whole database to the LLM on
every call. This is deliberately NOT an LLM call: it's cheap, fast,
deterministic keyword scoring against the business metadata layer
(ai/schema/business_metadata.py) and the extracted schema
(data/processed/schema_metadata.json). That keeps the expensive/slow LLM
call (SQL generation) focused on a small, high-signal prompt.

Scoring approach:
  1. Score each question-category (revenue, products, customers, ...) by
     how many of its keywords/table names appear in the question.
  2. Union the tables mapped to every category that scored above zero.
  3. Also directly match any table/column name mentioned literally in
     the question (handles specific asks like "show me suppliers").
  4. Always include the primary fact view (v_order_line_items) as a
     fallback if nothing scored — most business questions touch it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ai.schema.metadata_extractor import load_metadata
from ai.schema.business_metadata import QUESTION_CATEGORY_TABLES

# Keywords that hint at a question category, beyond just the category name
# itself and its mapped table names (which are also matched automatically).
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "revenue": ["revenue", "sales total", "earn", "income", "money", "worth", "amv", "aov", "average order"],
    "sales": ["sold", "sale", "sales", "order", "purchase", "transaction"],
    "products": ["product", "item", "sku", "catalog", "category", "categories"],
    "customers": ["customer", "client", "buyer", "account", "company"],
    "regions": ["region", "country", "territory", "geography", "state", "location", "area"],
    "trends": ["trend", "over time", "month", "monthly", "quarter", "quarterly", "year",
               "yoy", "mom", "growth", "growing", "declining", "decline", "grow"],
    "employees": ["employee", "rep", "sales rep", "staff", "salesperson"],
    "shipping": ["ship", "shipper", "carrier", "freight", "delivery"],
    "inventory": ["stock", "inventory", "supplier", "reorder", "warehouse"],
}

_WORD_RE = re.compile(r"[a-z0-9_]+")


@dataclass
class RetrievedSchema:
    matched_categories: list[str] = field(default_factory=list)
    tables: dict[str, dict] = field(default_factory=dict)  # name -> schema object dict
    metrics: dict = field(default_factory=dict)
    default_revenue_metric: str = ""
    date_range: dict = field(default_factory=dict)

    def to_prompt_text(self) -> str:
        """Render a compact, LLM-friendly text block. Deliberately NOT raw
        JSON — a terse column list reads better for SQL generation and
        uses far fewer tokens than a full JSON dump."""
        lines = [f"Data available (order dates range {self.date_range.get('min_order_date')} "
                 f"to {self.date_range.get('max_order_date')}):", ""]
        for name, obj in self.tables.items():
            kind = obj["object_type"].upper()
            lines.append(f"{kind} {name}: {obj['description']}")
            col_strs = [f"{c['name']} ({c['type']})" for c in obj["columns"]]
            lines.append(f"  columns: {', '.join(col_strs)}")
            if obj.get("primary_key"):
                lines.append(f"  primary key: {', '.join(obj['primary_key'])}")
            for fk in obj.get("foreign_keys", []):
                lines.append(f"  foreign key: {fk['column']} -> {fk['references_table']}.{fk['references_column']}")
            lines.append("")
        if self.metrics:
            lines.append("Known metrics (default aggregation):")
            for key, m in self.metrics.items():
                if key.split(".")[0] in self.tables:
                    lines.append(f"  {key}: {m['agg']} — {m['description']}")
            lines.append("")
        lines.append(f"Default revenue metric: {self.default_revenue_metric}")
        return "\n".join(lines)


def _score_categories(question: str) -> list[str]:
    q = question.lower()
    scores: dict[str, int] = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in q)  # substring match handles plurals ("customer" in "customers")
        if score > 0:
            scores[category] = score
    return sorted(scores, key=scores.get, reverse=True)


def _literal_table_mentions(question: str, all_object_names: list[str]) -> list[str]:
    words = set(_WORD_RE.findall(question.lower()))
    hits = []
    for name in all_object_names:
        # crude singular/plural match: "supplier" hits "suppliers"
        bare = name.lstrip("v_").rstrip("s")
        if name.lower() in words or bare in words:
            hits.append(name)
    return hits


def retrieve_relevant_schema(question: str, max_tables: int = 6,
                              extra_categories: list[str] | None = None) -> RetrievedSchema:
    metadata = load_metadata()
    objects = metadata["objects"]

    matched_categories = _score_categories(question)
    for cat in extra_categories or []:
        if cat not in matched_categories:
            matched_categories.append(cat)

    table_names: list[str] = []
    for cat in matched_categories:
        for t in QUESTION_CATEGORY_TABLES.get(cat, []):
            if t not in table_names and t in objects:
                table_names.append(t)

    for t in _literal_table_mentions(question, list(objects.keys())):
        if t not in table_names:
            table_names.append(t)

    if not table_names:
        # Fallback: the fact view answers most generic questions.
        table_names = ["v_order_line_items", "v_order_summary"]

    table_names = table_names[:max_tables]

    return RetrievedSchema(
        matched_categories=matched_categories,
        tables={name: objects[name] for name in table_names},
        metrics=metadata["metrics"],
        default_revenue_metric=metadata["default_revenue_metric"],
        date_range=metadata["date_range"],
    )
