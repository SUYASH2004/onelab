from fastapi import APIRouter

from app.api.v1.endpoints.reconciliation import router as reconciliation_router

router = APIRouter()
router.include_router(reconciliation_router, prefix="/v1", tags=["reconciliation"])

