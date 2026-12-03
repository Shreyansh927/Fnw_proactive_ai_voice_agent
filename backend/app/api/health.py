from fastapi import APIRouter

from ..config import settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "env": settings.app_env}


@router.get("/api/config")
async def config() -> dict:
    # Never expose secrets
    return settings.safe_dict()
