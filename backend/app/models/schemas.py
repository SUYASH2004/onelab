from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class UploadResponse(BaseModel):
    dataset_id: str
    transactions_rows: int
    settlements_rows: int


class ReconcileRequest(BaseModel):
    dataset_id: str = Field(..., description="Returned from /upload")


class Record(BaseModel):
    # Flexible record shape: normalization will standardize key fields but keep raw columns too.
    data: Dict[str, Any]


class MatchedRecord(BaseModel):
    txn: Dict[str, Any]
    settlement: Dict[str, Any]
    match_type: str
    flags: List[str] = Field(default_factory=list)


class ReconcileResponse(BaseModel):
    matched_records: List[MatchedRecord]
    unmatched_transactions: List[Dict[str, Any]]
    unmatched_settlements: List[Dict[str, Any]]
    stats: Dict[str, Any]

    @classmethod
    def from_service(cls, result: Any) -> "ReconcileResponse":
        return cls(
            matched_records=[
                MatchedRecord(
                    txn=m["txn"],
                    settlement=m["settlement"],
                    match_type=m["match_type"],
                    flags=m.get("flags", []),
                )
                for m in result.matched_records
            ],
            unmatched_transactions=result.unmatched_transactions,
            unmatched_settlements=result.unmatched_settlements,
            stats=result.stats,
        )


class ExplainRequest(BaseModel):
    dataset_id: str


class ExplainedIssue(BaseModel):
    category: str
    severity: str = "info"
    description: str
    examples: List[Dict[str, Any]] = Field(default_factory=list)


class ExplainResponse(BaseModel):
    issues: List[ExplainedIssue]
    narrative: str
    model: Optional[str] = None
    generated_at: datetime

