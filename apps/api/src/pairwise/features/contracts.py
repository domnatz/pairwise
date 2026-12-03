from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from pairwise.features.common import Source
from pairwise.reconciliation.run_lifecycle import RunState

Currency = Literal["PHP", "USD"]
RecordState = Literal["matched", "needs_review", "unmatched", "excluded"]


class View(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RunInput(BaseModel):
    workspace_id: UUID
    name: str = Field(min_length=1, max_length=120)
    currency: Currency
    from_date: date | None = None
    to_date: date | None = None
    tolerance: int = Field(default=3, ge=0, le=30)

    @field_validator("name", mode="before")
    @classmethod
    def trim(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def valid_dates(self) -> "RunInput":
        if self.from_date and self.to_date and self.from_date > self.to_date:
            raise ValueError("The start date must come before the end date.")
        return self


class RunView(View):
    id: UUID
    name: str
    currency: Currency
    from_date: date | None
    to_date: date | None
    tolerance: int
    status: RunState
    version: int
    algorithm: str
    config: dict[str, Any]
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class SourceTotals(BaseModel):
    eligible: int = 0
    matched: int = 0
    needs_review: int = 0
    unmatched: int = 0
    excluded: int = 0
    inflow: Decimal = Decimal("0.00")
    outflow: Decimal = Decimal("0.00")
    unresolved_inflow: Decimal = Decimal("0.00")
    unresolved_outflow: Decimal = Decimal("0.00")


class Summary(BaseModel):
    bank: SourceTotals = Field(default_factory=SourceTotals)
    internal: SourceTotals = Field(default_factory=SourceTotals)
    coverage: float | None = None
    exceptions: dict[str, int] = Field(default_factory=dict)


class RunDetail(BaseModel):
    run: RunView
    summary: Summary
    imports: list["ImportView"]


class RunListItem(BaseModel):
    run: RunView
    coverage: float | None
    needs_review: int


class RunPage(BaseModel):
    items: list[RunListItem]
    total: int


class ImportView(View):
    id: UUID
    source: Source
    filename: str
    size: int
    sha256: str
    sheets: list[str]
    mapping: dict[str, Any] | None
    confirmed: bool
    raw_available: bool = True
    duplicate: bool = False


class ImportInspect(BaseModel):
    headers: list[str]


class PreviewRow(BaseModel):
    row_number: int
    raw: dict[str, Any]
    transaction_date: date | None
    amount: Decimal | None
    direction: str | None
    reference: str
    description: str
    exclusion: str | None


class Preview(BaseModel):
    rows: list[PreviewRow]
    issues: list[PreviewRow]
    valid: int
    invalid: int
    outside_range: int
    totals: SourceTotals


class ConfirmImport(BaseModel):
    exclude_invalid: bool = False


class ExecuteRun(BaseModel):
    idempotency_key: UUID
    acknowledge_exclusions: bool = False


class RecordView(View):
    id: UUID
    row_number: int
    source: Source
    transaction_date: date | None
    amount: Decimal | None
    currency: Currency
    direction: str | None
    reference: str
    description: str
    status: RecordState
    flags: list[str]
    exclusion: str | None
    best_score: Decimal | None = None
    method: str | None = None


class RecordPage(BaseModel):
    items: list[RecordView]
    total: int


class CandidateView(View):
    id: UUID
    score: Decimal
    components: dict[str, Any]
    reasons: list[str]
    kind: Literal["fuzzy", "amount_mismatch"]
    counterpart: RecordView


class RecordDetail(BaseModel):
    record: RecordView
    raw: dict[str, Any]
    normalized_reference: str
    normalized_description: str
    filename: str
    candidates: list[CandidateView]
    match_id: UUID | None = None
    counterpart: RecordView | None = None
    decision_reason: str | None = None
    decided_at: datetime | None = None


class Decision(BaseModel):
    action: Literal["approve", "reject", "link", "undo"]
    record_id: UUID
    target_id: UUID
    version: int = Field(ge=0)
    reason: str = Field(default="", max_length=600)

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def require_reason(self) -> "Decision":
        if self.action != "approve" and not self.reason:
            raise ValueError("Enter a reason for this decision.")
        return self


class AuditView(View):
    id: UUID
    timestamp: datetime
    actor: str
    action: str
    entity_id: UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    reason: str | None
    algorithm: str | None


class AuditPage(BaseModel):
    items: list[AuditView]
    total: int
