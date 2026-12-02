from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from .api.scan_routes import router as scan_router


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


app = FastAPI(title="ScanBite API")
app.include_router(scan_router)


@app.get("/health")
async def health() -> HealthResponse:
    return HealthResponse()
