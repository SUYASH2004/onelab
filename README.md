# Payments Reconciliation System

Full-stack reconciliation platform for payment operations using:
- **FastAPI** (backend API)
- **Streamlit** (interactive frontend)
- **Groq LLM API** (mismatch explanation layer)

The matching logic is deterministic and code-driven.  
The LLM is used only to explain already-detected mismatches.

## Project Overview

This project compares:
- **Platform transactions** (internal records)
- **Bank settlements** (external settlement records)

It performs multi-pass reconciliation and produces:
- `matched_records`
- `unmatched_transactions`
- `unmatched_settlements`

It also detects and flags important edge cases:
- transactions settled in the next month (timing issue)
- duplicate transactions
- rounding mismatches
- refunds without original transactions

Then, the Groq explanation endpoint categorizes mismatch causes and generates human-readable summaries.

## Tech Stack

- Python 3.13+
- FastAPI + Uvicorn
- Streamlit
- Pandas
- python-dotenv
- Groq API (OpenAI-compatible chat completions endpoint)

## Folder Structure

```
one/
  backend/
    app/
      api/
      models/
      services/
      utils/
      main.py
    scripts/
      generate_synthetic.py
    requirements.txt
    .env
  frontend/
    app.py
    requirements.txt
    .env (optional)
  .env.example
  ARCHITECTURE.md
  README.md
```

## How To Run Backend

From project root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
pip install --only-binary=:all: -r requirements.txt
```

Start FastAPI:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Backend URL: `http://127.0.0.1:8000`  
Swagger docs: `http://127.0.0.1:8000/docs`

## How To Run Frontend

Open a new terminal:

```powershell
cd frontend
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
pip install --only-binary=:all: -r requirements.txt
streamlit run app.py
```

Frontend opens in your browser (usually `http://localhost:8501`).

If backend is running on a different URL, set:

```powershell
set BACKEND_URL=http://127.0.0.1:8000
```

## How To Test

### Option A: Synthetic test data (recommended)

Generate sample CSVs:

```powershell
cd backend
.\.venv\Scripts\python scripts\generate_synthetic.py
```

Generated files:
- `backend/synthetic_out/transactions.csv`
- `backend/synthetic_out/settlements.csv`

### Test flow in Streamlit

1. Upload both CSV files.
2. Click **Upload**.
3. Click **Reconcile**.
4. Verify tables and metrics:
   - matched records
   - unmatched transactions
   - unmatched settlements
   - mismatch counts and amount difference chart
5. Click **Explain mismatches (Groq)**.
6. Verify issue categories and narrative summary.

### Option B: Real data

Upload your real transaction and settlement CSV exports.  
The backend infers schema from similar column names (no strict hardcoded column names required).

## Groq Setup Instructions

### 1) Configure API key

Create or update `backend/.env`:

```env
GROQ_API_KEY=your_real_groq_api_key
GROQ_MODEL=llama-3.3-70b-versatile
```

Notes:
- `GROQ_API_KEY` is required.
- `GROQ_MODEL` is optional but recommended to pin explicitly.
- If a model is deprecated, replace with a currently supported model from Groq docs.

### 2) Restart backend after .env changes

After changing `.env`, restart FastAPI so new env values are loaded.

### 3) Common Groq errors

- **Missing key**: `GROQ_API_KEY is missing`
  - Fix: add key in `backend/.env`.
- **400 model decommissioned**
  - Fix: change `GROQ_MODEL` to a supported one.
- **401 unauthorized**
  - Fix: verify key is correct and active.

## API Endpoints

- `POST /v1/upload`  
  Upload transaction and settlement CSV files.

- `POST /v1/reconcile`  
  Run deterministic reconciliation for a previously uploaded dataset.

- `POST /v1/explain`  
  Send unmatched outputs to Groq for categorized explanations.

## Notes

- Reconciliation is deterministic and implemented in code.
- LLM output is parsing-safe and used only for explanation.
- In-memory dataset store is used for local development.
- For production, replace storage with persistent DB/object storage and add auth.

---

For deeper implementation details, see `ARCHITECTURE.md`.

