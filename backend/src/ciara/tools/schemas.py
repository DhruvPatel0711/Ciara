"""Tool catalogue and argument contracts (gap_research.md §1, §4). Validated server-side; extra fields rejected."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ToolName = Literal[
    "aggregate_metric", "profile_table", "preview_rows", "search_column_values", "clarify",
    "execute_readonly_sql", "apply_transform", "run_stats", "create_chart", "render_report",
]
StatsMethod = Literal[
    "frequency", "describe", "quantiles", "welch_t", "paired_t", "mann_whitney", "welch_anova",
    "kruskal_wallis", "chi_square", "fisher", "two_proportion", "pearson", "spearman", "ols",
    "logit", "bootstrap_ci", "power",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileTableArgs(Strict):
    table_id: str
    columns: list[str] | None = None


class PreviewRowsArgs(Strict):
    table_id: str
    columns: list[str] | None = None
    limit: int = Field(20, le=50)


class SearchColumnValuesArgs(Strict):
    table_id: str
    column: str
    query: str = Field(max_length=100)
    limit: int = Field(20, le=50)


class ClarifyArgs(Strict):
    question: str = Field(max_length=300)
    reason: Literal["metric", "period", "grain", "population", "missing_column", "ambiguous_value", "policy"]
    options: list[str] = []


class ExecuteReadonlySqlArgs(Strict):
    sql: str
    row_limit: int = Field(le=1_000_000)
    timeout_s: int = Field(15, le=45)
    purpose: str


class Period(Strict):
    start: str  # ISO date, inclusive
    end: str  # ISO date, exclusive
    label: str


class AggregateMetricArgs(Strict):
    """Fixed tool: the engine builds the SQL from these typed args (no model-written SQL in v1)."""

    table_id: str
    metric: str
    group_by: list[str] = Field(max_length=2)
    period: Period | None = None
    sort: Literal["value_desc", "value_asc", "natural"] = "value_desc"


class RunStatsArgs(Strict):
    method: StatsMethod
    table_id: str
    outcome: str | None = None
    group: str | None = None
    predictors: list[str] = []
    alpha: float = Field(0.05, gt=0, lt=0.5)
    correction: Literal["none", "holm", "bh"] = "none"
    seed: int = 42


TOOL_ARGS: dict[str, type[Strict]] = {
    "aggregate_metric": AggregateMetricArgs,
    "profile_table": ProfileTableArgs,
    "preview_rows": PreviewRowsArgs,
    "search_column_values": SearchColumnValuesArgs,
    "clarify": ClarifyArgs,
    "execute_readonly_sql": ExecuteReadonlySqlArgs,
    "run_stats": RunStatsArgs,
    # apply_transform, create_chart, render_report: schemas land with their engines (P2–P4).
}


class PlanStep(Strict):
    id: str
    tool: ToolName
    purpose: str
    args: dict
    depends_on: list[str] = []


class AnalysisPlan(Strict):
    question: str
    needs_clarification: bool
    clarifying_question: str | None  # required + nullable: Groq strict mode needs every field required
    steps: list[PlanStep]
    risk: Literal["low", "medium", "high"]


def validate_step(step: PlanStep) -> Strict | None:
    """Raise pydantic.ValidationError on bad args; None for tools whose schema is not built yet."""
    model = TOOL_ARGS.get(step.tool)
    return model.model_validate(step.args) if model else None
