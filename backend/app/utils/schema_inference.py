from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

import pandas as pd
from pydantic import BaseModel


def _norm_name(name: str) -> str:
    # Lowercase and remove non-alphanumerics for fuzzy matching.
    return re.sub(r"[^a-z0-9]+", "", name.lower().strip())


def _best_match(columns: List[str], patterns: List[str]) -> Optional[str]:
    """
    Return a column name whose normalized form contains all tokens in some pattern.
    patterns are already normalized token strings (e.g. "txnid", "transactionid")
    """
    norm_cols = {c: _norm_name(c) for c in columns}
    # Prefer more specific patterns first.
    for pat in patterns:
        for col, n in norm_cols.items():
            if pat in n:
                return col
    # Token-based fallback: require all tokens present
    token_patterns = [re.findall(r"[a-z0-9]+", p) for p in patterns]
    for tokens in token_patterns:
        for col, n in norm_cols.items():
            if all(t in n for t in tokens if t):
                return col
    return None


def _required(col: Optional[str], field: str, kind: str, columns: List[str]) -> str:
    if not col:
        raise ValueError(f"Could not infer required {kind} field '{field}' from columns: {columns}")
    return col


class TxnSchema(BaseModel):
    txn_id: str
    amount: str
    created_at: str
    status: str


class SettlementSchema(BaseModel):
    settlement_id: str
    txn_id: Optional[str] = None
    amount: str
    settled_at: str


def infer_txn_schema(df: pd.DataFrame) -> TxnSchema:
    cols = list(df.columns)
    txn_id = _best_match(cols, ["txnid", "transactionid", "txnid", "paymentid", "orderid", "referenceid"])
    amount = _best_match(cols, ["amount", "amt", "value", "netamount", "grossamount"])
    created_at = _best_match(cols, ["createdat", "createddate", "transactiondate", "txndate", "date", "time"])
    status = _best_match(cols, ["status", "state", "type"])

    return TxnSchema(
        txn_id=_required(txn_id, "txn_id", "transactions", cols),
        amount=_required(amount, "amount", "transactions", cols),
        created_at=_required(created_at, "created_at", "transactions", cols),
        status=_required(status, "status", "transactions", cols),
    )


def infer_settlement_schema(df: pd.DataFrame) -> SettlementSchema:
    cols = list(df.columns)
    settlement_id = _best_match(cols, ["settlementid", "payoutid", "batchid", "bankref", "reference", "utr", "rrn"])
    txn_id = _best_match(cols, ["txnid", "transactionid", "txnid", "paymentid", "orderid"])
    amount = _best_match(cols, ["amount", "amt", "value", "netamount", "grossamount"])
    settled_at = _best_match(cols, ["settledat", "settlementdate", "payoutdate", "valuedate", "date", "time"])

    # settlements.txn_id is nullable in schema; if we can't find it, it's fine.
    return SettlementSchema(
        settlement_id=_required(settlement_id, "settlement_id", "settlements", cols),
        txn_id=txn_id,
        amount=_required(amount, "amount", "settlements", cols),
        settled_at=_required(settled_at, "settled_at", "settlements", cols),
    )

