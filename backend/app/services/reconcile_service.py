from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from app.utils.logging import get_logger
from app.utils.schema_inference import infer_settlement_schema, infer_txn_schema

log = get_logger(__name__)


@dataclass
class ReconcileResult:
    matched_records: List[Dict[str, Any]]
    unmatched_transactions: List[Dict[str, Any]]
    unmatched_settlements: List[Dict[str, Any]]
    stats: Dict[str, Any]


def _to_dt_series(s: pd.Series) -> pd.Series:
    dt = pd.to_datetime(s, errors="coerce", utc=True)
    # keep as timezone-aware UTC; UI can render or convert
    return dt


def _norm_amount(s: pd.Series) -> pd.Series:
    amt = pd.to_numeric(s, errors="coerce")
    return amt.round(2)


def _safe_str(s: pd.Series) -> pd.Series:
    return s.astype("string").fillna(pd.NA).astype("string")


def _as_records(df: pd.DataFrame) -> List[Dict[str, Any]]:
    return df.where(pd.notnull(df), None).to_dict(orient="records")


def _find_sum_match(
    candidates: List[Tuple[int, float]],
    target: float,
    max_items: int = 5,
    tol: float = 0.01,
) -> Optional[List[int]]:
    """
    Small bounded backtracking for batch settlements.
    candidates: list of (row_index, amount)
    Returns list of row_indices whose amounts sum to target (within tolerance).
    """
    candidates = [(i, a) for (i, a) in candidates if pd.notna(a)]
    candidates.sort(key=lambda x: x[1], reverse=True)

    best: Optional[List[int]] = None

    def dfs(start: int, picked: List[int], total: float) -> bool:
        nonlocal best
        if len(picked) > max_items:
            return False
        if abs(total - target) <= tol:
            best = picked[:]
            return True
        if total > target + tol:
            return False
        for j in range(start, len(candidates)):
            idx, amt = candidates[j]
            if dfs(j + 1, picked + [idx], total + float(amt)):
                return True
        return False

    dfs(0, [], 0.0)
    return best


def reconcile_dataset(txns_raw: pd.DataFrame, settlements_raw: pd.DataFrame) -> ReconcileResult:
    """
    Deterministic reconciliation:
      - normalize
      - multi-pass matching
      - detect edge cases and attach flags
    """
    tx_schema = infer_txn_schema(txns_raw)
    st_schema = infer_settlement_schema(settlements_raw)

    tx = txns_raw.copy()
    st = settlements_raw.copy()

    # Normalize + create canonical columns
    tx["_txn_id"] = _safe_str(tx[tx_schema.txn_id])
    tx["_amount"] = _norm_amount(tx[tx_schema.amount])
    tx["_created_at"] = _to_dt_series(tx[tx_schema.created_at])
    tx["_status"] = _safe_str(tx[tx_schema.status]).str.upper()

    st["_settlement_id"] = _safe_str(st[st_schema.settlement_id])
    st["_txn_id"] = _safe_str(st[st_schema.txn_id]) if st_schema.txn_id else pd.Series([pd.NA] * len(st))
    st["_amount"] = _norm_amount(st[st_schema.amount])
    st["_settled_at"] = _to_dt_series(st[st_schema.settled_at])

    # Base flags (edge-case detection)
    txn_flags: Dict[int, Set[str]] = {i: set() for i in tx.index}
    st_flags: Dict[int, Set[str]] = {i: set() for i in st.index}

    # Duplicate transactions (same txn_id appears multiple times)
    dup_mask = tx["_txn_id"].notna() & tx["_txn_id"].duplicated(keep=False)
    for i in tx.index[dup_mask]:
        txn_flags[int(i)].add("duplicate_transaction_id")

    # Refunds without matching original txn row (same txn_id having a SUCCESS somewhere)
    is_refund = tx["_status"].fillna("").str.contains("REFUND", regex=False)
    has_success_for_id = (
        tx.loc[tx["_status"].fillna("").str.contains("SUCCESS", regex=False), "_txn_id"]
        .dropna()
        .value_counts()
    )
    for i, row in tx.loc[is_refund].iterrows():
        tid = row["_txn_id"]
        if pd.isna(tid) or has_success_for_id.get(tid, 0) == 0:
            txn_flags[int(i)].add("refund_without_original_transaction")

    # Index helpers
    unmatched_tx_idx: Set[int] = set(map(int, tx.index))
    unmatched_st_idx: Set[int] = set(map(int, st.index))

    matched: List[Dict[str, Any]] = []

    def add_match(tx_i: int, st_i: int, match_type: str) -> None:
        unmatched_tx_idx.discard(tx_i)
        unmatched_st_idx.discard(st_i)

        flags = sorted(list(txn_flags[tx_i] | st_flags[st_i]))
        matched.append(
            {
                "txn": tx.loc[tx_i].dropna().to_dict(),
                "settlement": st.loc[st_i].dropna().to_dict(),
                "match_type": match_type,
                "flags": flags,
            }
        )

    # Pass 1: exact match txn_id + amount
    log.info("Pass1: exact match txn_id+amount")
    st_key = (
        st.loc[list(unmatched_st_idx), ["_txn_id", "_amount"]]
        .dropna(subset=["_txn_id", "_amount"])
        .reset_index()
    )
    st_map: Dict[Tuple[str, float], List[int]] = {}
    for _, r in st_key.iterrows():
        key = (str(r["_txn_id"]), float(r["_amount"]))
        st_map.setdefault(key, []).append(int(r["index"]))

    for tx_i in list(unmatched_tx_idx):
        r = tx.loc[tx_i]
        if pd.isna(r["_txn_id"]) or pd.isna(r["_amount"]):
            continue
        key = (str(r["_txn_id"]), float(r["_amount"]))
        if key in st_map and st_map[key]:
            st_i = st_map[key].pop(0)
            if st_i in unmatched_st_idx:
                add_match(tx_i, st_i, "exact_txn_id_amount")

    # Pass 1b: txn_id match but small rounding mismatch
    log.info("Pass1b: txn_id match with rounding mismatch")
    st_by_id: Dict[str, List[int]] = {}
    for st_i in list(unmatched_st_idx):
        tid = st.loc[st_i, "_txn_id"]
        if pd.isna(tid):
            continue
        st_by_id.setdefault(str(tid), []).append(st_i)

    for tx_i in list(unmatched_tx_idx):
        tid = tx.loc[tx_i, "_txn_id"]
        if pd.isna(tid):
            continue
        tid_s = str(tid)
        if tid_s not in st_by_id:
            continue
        tx_amt = tx.loc[tx_i, "_amount"]
        if pd.isna(tx_amt):
            continue
        # Pick closest amount if within 0.02 but not exactly equal.
        best: Optional[Tuple[int, float]] = None
        for st_i in st_by_id[tid_s]:
            if st_i not in unmatched_st_idx:
                continue
            st_amt = st.loc[st_i, "_amount"]
            if pd.isna(st_amt):
                continue
            diff = abs(float(tx_amt) - float(st_amt))
            if 0 < diff <= 0.02:
                if best is None or diff < best[1]:
                    best = (st_i, diff)
        if best is not None:
            st_i = best[0]
            txn_flags[tx_i].add("rounding_mismatch")
            st_flags[st_i].add("rounding_mismatch")
            add_match(tx_i, st_i, "txn_id_rounding_close")

    # Pass 2: amount + date window (+/- 2 days), closest date wins
    log.info("Pass2: amount + date window matching")
    st_amt_groups: Dict[float, List[int]] = {}
    for st_i in list(unmatched_st_idx):
        amt = st.loc[st_i, "_amount"]
        if pd.isna(amt):
            continue
        st_amt_groups.setdefault(float(amt), []).append(st_i)

    for tx_i in list(unmatched_tx_idx):
        tx_amt = tx.loc[tx_i, "_amount"]
        tx_dt = tx.loc[tx_i, "_created_at"]
        if pd.isna(tx_amt) or pd.isna(tx_dt):
            continue
        candidates = st_amt_groups.get(float(tx_amt), [])
        if not candidates:
            continue
        best: Optional[Tuple[int, float]] = None
        for st_i in candidates:
            if st_i not in unmatched_st_idx:
                continue
            st_dt = st.loc[st_i, "_settled_at"]
            if pd.isna(st_dt):
                continue
            delta_days = abs((st_dt - tx_dt).total_seconds()) / 86400.0
            if delta_days <= 2.0:
                if best is None or delta_days < best[1]:
                    best = (st_i, delta_days)
        if best is not None:
            add_match(tx_i, best[0], "amount_date_window")

    # Pass 3: batch settlements (one settlement == sum of multiple txns)
    log.info("Pass3: batch settlement sum matching")
    # For each remaining settlement, attempt to match 2-5 txns within +/-2 days
    for st_i in list(unmatched_st_idx):
        st_amt = st.loc[st_i, "_amount"]
        st_dt = st.loc[st_i, "_settled_at"]
        if pd.isna(st_amt) or pd.isna(st_dt):
            continue
        # Candidate txns: unmatched, with created_at within window, positive amounts only (batch)
        cand: List[Tuple[int, float]] = []
        for tx_i in unmatched_tx_idx:
            tx_amt = tx.loc[tx_i, "_amount"]
            tx_dt = tx.loc[tx_i, "_created_at"]
            if pd.isna(tx_amt) or pd.isna(tx_dt):
                continue
            if float(tx_amt) <= 0:
                continue
            if abs((st_dt - tx_dt).total_seconds()) / 86400.0 <= 2.0:
                cand.append((tx_i, float(tx_amt)))
        picked = _find_sum_match(cand, float(st_amt), max_items=5, tol=0.01)
        if picked:
            # Represent this as one matched record with a synthetic txn "group"
            for tx_i in picked:
                unmatched_tx_idx.discard(tx_i)
            unmatched_st_idx.discard(st_i)

            # flags: timing mismatch if crosses month boundary (group-based)
            flags: Set[str] = set(st_flags[st_i])
            for tx_i in picked:
                flags |= txn_flags[tx_i]

            matched.append(
                {
                    "txn": {
                        "_grouped_txn_ids": [str(tx.loc[i, "_txn_id"]) for i in picked],
                        "_grouped_count": len(picked),
                        "_grouped_amount_sum": round(float(sum(tx.loc[i, '_amount'] for i in picked)), 2),
                        "_grouped_created_at_min": (
                            tx.loc[picked, "_created_at"].min().isoformat()
                            if pd.notna(tx.loc[picked, "_created_at"].min())
                            else None
                        ),
                        "_grouped_created_at_max": (
                            tx.loc[picked, "_created_at"].max().isoformat()
                            if pd.notna(tx.loc[picked, "_created_at"].max())
                            else None
                        ),
                        "match_note": "Group match (batch settlement): settlement amount equals sum of multiple transactions",
                    },
                    "settlement": st.loc[st_i].dropna().to_dict(),
                    "match_type": "batch_sum_match",
                    "flags": sorted(list(flags)),
                }
            )

    # Timing issue: txn in one month, settlement in next month (detect even if matched already)
    # We detect by txn_id correlation where possible, otherwise by closest amount/date.
    log.info("Detect timing issues (next-month settlements)")
    st_by_id_all: Dict[str, List[int]] = {}
    for st_i in st.index:
        tid = st.loc[st_i, "_txn_id"]
        if pd.isna(tid):
            continue
        st_by_id_all.setdefault(str(tid), []).append(int(st_i))

    for tx_i in tx.index:
        tid = tx.loc[tx_i, "_txn_id"]
        if pd.isna(tid):
            continue
        tx_dt = tx.loc[tx_i, "_created_at"]
        if pd.isna(tx_dt):
            continue
        for st_i in st_by_id_all.get(str(tid), []):
            st_dt = st.loc[st_i, "_settled_at"]
            if pd.isna(st_dt):
                continue
            # Next-month boundary
            if (tx_dt.year, tx_dt.month) != (st_dt.year, st_dt.month):
                # Specifically "next month" not arbitrary; allow year rollover.
                tx_month_start = (
                    pd.Timestamp(tx_dt)
                    .tz_convert("UTC")
                    .replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                )
                next_month_start = tx_month_start + pd.offsets.MonthBegin(1)
                next_next_month_start = next_month_start + pd.offsets.MonthBegin(1)
                if next_month_start <= st_dt < next_next_month_start:
                    txn_flags[int(tx_i)].add("timing_settled_next_month")
                    st_flags[int(st_i)].add("timing_settled_next_month")

    # Build unmatched outputs with flags
    unmatched_tx = tx.loc[sorted(list(unmatched_tx_idx))].copy()
    if len(unmatched_tx) > 0:
        unmatched_tx["_flags"] = [sorted(list(txn_flags[int(i)])) for i in unmatched_tx.index]

    unmatched_st = st.loc[sorted(list(unmatched_st_idx))].copy()
    if len(unmatched_st) > 0:
        unmatched_st["_flags"] = [sorted(list(st_flags[int(i)])) for i in unmatched_st.index]

    # Basic stats
    stats = {
        "matched_count": len(matched),
        "unmatched_transactions_count": int(len(unmatched_tx)),
        "unmatched_settlements_count": int(len(unmatched_st)),
        "unmatched_transactions_total_amount": float(unmatched_tx["_amount"].sum()) if len(unmatched_tx) else 0.0,
        "unmatched_settlements_total_amount": float(unmatched_st["_amount"].sum()) if len(unmatched_st) else 0.0,
        "amount_difference_unmatched_txns_minus_settlements": float(
            (unmatched_tx["_amount"].sum() if len(unmatched_tx) else 0.0)
            - (unmatched_st["_amount"].sum() if len(unmatched_st) else 0.0)
        ),
        "inferred_schema": {
            "transactions": tx_schema.model_dump(),
            "settlements": st_schema.model_dump(),
        },
    }

    return ReconcileResult(
        matched_records=matched,
        unmatched_transactions=_as_records(unmatched_tx),
        unmatched_settlements=_as_records(unmatched_st),
        stats=stats,
    )

