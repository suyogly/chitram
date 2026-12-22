from fastapi import APIRouter

from chitram import pipeline

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health():
    return {"ok": True, "doctor": pipeline.doctor()}
