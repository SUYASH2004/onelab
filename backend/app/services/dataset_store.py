from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Dict, Optional

import pandas as pd


@dataclass
class Dataset:
    txns_df: pd.DataFrame
    settlements_df: pd.DataFrame


class DatasetStore:
    """
    Minimal in-memory store so the UI can:
      1) upload CSVs
      2) reconcile using dataset_id
      3) explain mismatches based on last reconciliation

    For production, swap with a DB / object storage and add auth + TTL.
    """

    def __init__(self) -> None:
        self._datasets: Dict[str, Dataset] = {}
        self._reconciliations: Dict[str, object] = {}

    def create_dataset(self, txns_df: pd.DataFrame, settlements_df: pd.DataFrame) -> str:
        dataset_id = secrets.token_urlsafe(16)
        self._datasets[dataset_id] = Dataset(txns_df=txns_df, settlements_df=settlements_df)
        if dataset_id in self._reconciliations:
            del self._reconciliations[dataset_id]
        return dataset_id

    def get_dataset(self, dataset_id: str) -> Optional[Dataset]:
        return self._datasets.get(dataset_id)

    def save_reconciliation(self, dataset_id: str, result: object) -> None:
        self._reconciliations[dataset_id] = result

    def get_reconciliation(self, dataset_id: str) -> Optional[object]:
        return self._reconciliations.get(dataset_id)


dataset_store = DatasetStore()

