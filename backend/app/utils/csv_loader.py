from __future__ import annotations

import io

import pandas as pd
from fastapi import UploadFile


async def load_csv_to_df(file: UploadFile) -> pd.DataFrame:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise ValueError("Only .csv files are supported")

    raw = await file.read()
    if not raw:
        raise ValueError(f"Empty file: {file.filename}")

    try:
        # Try utf-8 first; fallback to latin-1 for common bank exports.
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        return pd.read_csv(io.StringIO(text))
    except Exception as e:
        raise ValueError(f"Failed to parse CSV '{file.filename}': {e}")

