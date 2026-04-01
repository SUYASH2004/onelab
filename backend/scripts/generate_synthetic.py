from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd


def _dt(days_from_start: int) -> datetime:
    base = datetime(2026, 2, 25, 10, 0, 0, tzinfo=timezone.utc)
    return base + timedelta(days=days_from_start, minutes=random.randint(0, 600))


def generate(out_dir: Path, n: int = 200, seed: int = 7) -> None:
    """
    Bonus: generate synthetic CSVs with programmatic edge cases:
      - timing delays (some settle next month)
      - duplicates
      - rounding differences
      - orphan refunds
      - batch settlements (one settlement sums multiple txns)
    """
    random.seed(seed)
    out_dir.mkdir(parents=True, exist_ok=True)

    txns = []
    settlements = []

    for i in range(n):
        txn_id = f"TXN{i:05d}"
        amt = round(random.uniform(10, 500), 2)
        created_at = _dt(random.randint(0, 20))
        status = "SUCCESS"

        # Introduce refunds (some orphan)
        if random.random() < 0.06:
            status = "REFUND"
            amt = -abs(amt)

        txns.append(
            {
                "txn_id": txn_id,
                "amount": amt,
                "created_at": created_at.isoformat(),
                "status": status,
            }
        )

        # Create settlement for most SUCCESS txns; skip some to create missing settlements
        if status == "SUCCESS" and random.random() < 0.92:
            settle_dt = created_at + timedelta(days=random.randint(0, 3))
            # timing issue: some settle next month
            if random.random() < 0.05:
                settle_dt = (created_at + pd.offsets.MonthBegin(1)).to_pydatetime().replace(tzinfo=timezone.utc)
            settle_amt = amt
            # rounding mismatch: small difference
            if random.random() < 0.05:
                settle_amt = round(amt + random.choice([-0.01, 0.01, 0.02, -0.02]), 2)

            settlements.append(
                {
                    "settlement_id": f"SET{i:05d}",
                    "txn_id": txn_id,
                    "amount": settle_amt,
                    "settled_at": settle_dt.isoformat(),
                }
            )

    # duplicates
    for _ in range(max(1, n // 50)):
        d = random.choice(txns)
        txns.append({**d})

    # batch settlements: sum multiple unmatched SUCCESS txns on same day
    tx_df = pd.DataFrame(txns)
    tx_df["created_at_dt"] = pd.to_datetime(tx_df["created_at"], utc=True, errors="coerce")
    success = tx_df[(tx_df["status"] == "SUCCESS") & tx_df["created_at_dt"].notna()].sample(n=min(10, len(tx_df)), random_state=seed)
    if len(success) >= 3:
        batch = success.head(3)
        batch_amount = round(float(batch["amount"].sum()), 2)
        batch_settle_dt = batch["created_at_dt"].max() + timedelta(days=1)
        settlements.append(
            {
                "settlement_id": "SET_BATCH_00001",
                "txn_id": None,  # simulate batch without txn mapping
                "amount": batch_amount,
                "settled_at": batch_settle_dt.isoformat(),
            }
        )
        # remove individual settlements if present (to force group matching)
        settlements = [s for s in settlements if s.get("txn_id") not in set(batch["txn_id"].tolist())]

    pd.DataFrame(txns).to_csv(out_dir / "transactions.csv", index=False)
    pd.DataFrame(settlements).to_csv(out_dir / "settlements.csv", index=False)


if __name__ == "__main__":
    generate(Path("synthetic_out"))
    print("Wrote synthetic_out/transactions.csv and synthetic_out/settlements.csv")

