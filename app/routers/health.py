from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])

_ready = True


@router.get("/healthz", summary="Liveness probe")
async def liveness() -> JSONResponse:
    """Kubernetes liveness probe — always returns 200 if the process is alive."""
    return JSONResponse({"status": "alive"})


@router.get("/readyz", summary="Readiness probe")
async def readiness() -> JSONResponse:
    """Kubernetes readiness probe — returns 200 when ready to serve traffic."""
    if not _ready:
        return JSONResponse({"status": "not ready"}, status_code=503)
    return JSONResponse({"status": "ready"})
