"""Tool catalogue and argument contracts (gap_research.md §1, §4). Validated server-side; extra fields rejected."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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


class CalcFilter(Strict):
    """One condition on one column; conditions on different columns are joined with AND."""

    column: str
    op: Literal["is", "is_not", "gt", "ge", "lt", "le", "empty", "not_empty"]
    values: list[str | int | float] = Field([], max_length=50)

    @model_validator(mode="after")
    def value_count(self):
        n = len(self.values)
        if (self.op in ("empty", "not_empty") and n) or (self.op in ("is", "is_not") and not n) or (self.op in ("gt", "ge", "lt", "le") and n != 1):
            raise ValueError(f"'{self.op}' does not take {n} value(s)")
        return self


class CalculateArgs(Strict):
    """Any file: one measure, over all rows, by one column, or along time. The engine builds the SQL."""

    metric: str | None = None  # a metric of the data card, or use how + column
    how: Literal["count", "count_distinct", "sum", "avg", "median", "min", "max"] | None = None
    column: str | None = None
    group_by: str | None = None
    grain: Literal["day", "week", "month", "quarter", "year", "weekday"] | None = None
    time_column: str | None = None  # the file's first date column when left out
    period: str | None = Field(None, max_length=60)  # words ("last quarter"), read again on every run so a pinned tile moves on
    filters: list[CalcFilter] = Field([], max_length=8)
    sort: Literal["desc", "asc"] = "desc"
    top: int = Field(12, ge=1, le=100)
    chart: Literal["pie"] | None = None  # asked for by name; drawn only when the groups are parts of a whole
    rest: Literal["other", "drop"] = "other"  # groups past `top`: worked out together as one row, or left out and said so

    @model_validator(mode="after")
    def one_measure(self):
        if (self.metric is None) == (self.how is None):
            raise ValueError("give either metric or how")
        if (self.column is not None) != (self.how not in (None, "count")):
            raise ValueError("column goes with every how except count")
        if self.group_by and self.grain:
            raise ValueError("group by a column or by time, not both")
        return self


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
