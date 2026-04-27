import logging

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.metrics import create_instrumentator
from app.routers import health, items

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up onlab-app")
    yield
    logger.info("Shutting down onlab-app")


app = FastAPI(
    title="Onlab App",
    description=(
        "Traffic simulation target for Agentic Kubernetes Management. "
        "Exposes Prometheus metrics and standard CRUD endpoints."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

instrumentator = create_instrumentator()
instrumentator.instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

app.include_router(health.router)
app.include_router(items.router)


@app.get("/", include_in_schema=False)
async def root() -> JSONResponse:
    return JSONResponse({"service": "onlab-app", "docs": "/docs", "metrics": "/metrics"})
