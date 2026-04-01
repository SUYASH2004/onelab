from fastapi import APIRouter, File, HTTPException, UploadFile

from app.models.schemas import ExplainRequest, ExplainResponse, ReconcileRequest, ReconcileResponse, UploadResponse
from app.services.dataset_store import dataset_store
from app.services.explain_service import explain_mismatches
from app.services.reconcile_service import reconcile_dataset
from app.utils.csv_loader import load_csv_to_df
from app.utils.logging import get_logger

router = APIRouter()
log = get_logger(__name__)


@router.post("/upload", response_model=UploadResponse)
async def upload_csvs(
    transactions_file: UploadFile = File(...),
    settlements_file: UploadFile = File(...),
):
    """
    Upload two CSVs and store them in-memory under a dataset_id.
    No reconciliation is performed here by design.
    """
    try:
        txns_df = await load_csv_to_df(transactions_file)
        set_df = await load_csv_to_df(settlements_file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    dataset_id = dataset_store.create_dataset(txns_df=txns_df, settlements_df=set_df)
    log.info("Uploaded dataset %s (txns=%d, settlements=%d)", dataset_id, len(txns_df), len(set_df))
    return UploadResponse(dataset_id=dataset_id, transactions_rows=len(txns_df), settlements_rows=len(set_df))


@router.post("/reconcile", response_model=ReconcileResponse)
def reconcile(req: ReconcileRequest):
    dataset = dataset_store.get_dataset(req.dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="dataset_id not found; upload first")

    try:
        result = reconcile_dataset(dataset.txns_df, dataset.settlements_df)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    dataset_store.save_reconciliation(req.dataset_id, result)
    log.info(
        "Reconciled dataset %s (matched=%d, unmatched_txns=%d, unmatched_settlements=%d)",
        req.dataset_id,
        len(result.matched_records),
        len(result.unmatched_transactions),
        len(result.unmatched_settlements),
    )
    return ReconcileResponse.from_service(result)


@router.post("/explain", response_model=ExplainResponse)
def explain(req: ExplainRequest):
    dataset = dataset_store.get_dataset(req.dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="dataset_id not found; upload first")

    rec = dataset_store.get_reconciliation(req.dataset_id)
    if rec is None:
        raise HTTPException(status_code=400, detail="No reconciliation result yet; call /reconcile first")

    try:
        explanation = explain_mismatches(
            unmatched_txns=rec.unmatched_transactions,
            unmatched_settlements=rec.unmatched_settlements,
        )
        return explanation
    except ValueError as e:
        # Common: missing GROQ_API_KEY or Groq returned 4xx with details.
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.exception("Unexpected error while explaining mismatches")
        raise HTTPException(status_code=500, detail=f"Unexpected server error during explain: {e}")

