"""FastAPI application entry point."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
import logging
import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from rsna_badge2study.config import settings
from rsna_badge2study.database import initialize_database, save_scanned_patient
from rsna_badge2study.mwl_server import start_dicom_server
from rsna_badge2study.qr_parser import parse_badge_qr

LOGGER = logging.getLogger(__name__)
_TEMPLATE_DIR = Path(__file__).parent / "templates"
router = APIRouter(prefix=settings.app_base_path)


class ScanRequest(BaseModel):
    """Raw QR payload submitted by the browser scanner."""
    payload: str


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize persistence and start/stop the combined DICOM SCP."""
    initialize_database()
    settings.dicom_storage_directory.mkdir(parents=True, exist_ok=True)
    dicom_server = start_dicom_server()
    try:
        yield
    finally:
        LOGGER.info("Stopping DICOM MWL/Storage SCP")
        dicom_server.shutdown()


app = FastAPI(
    title="RSNA Badge2Study",
    description="QR intake and DICOM workflow management.",
    version="0.1.0",
    docs_url=f"{settings.app_base_path}/docs",
    openapi_url=f"{settings.app_base_path}/openapi.json",
    lifespan=lifespan,
)


@router.get("/", include_in_schema=False)
async def index() -> FileResponse:
    """Serve the QR scanner UI."""
    return FileResponse(_TEMPLATE_DIR / "index.html")


@router.post("/api/scan", tags=["scan"])
async def scan_badge(request: ScanRequest) -> dict[str, str | int]:
    """Parse a badge QR code and store its initial DICOM worklist entry."""
    try:
        patient = parse_badge_qr(request.payload)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return save_scanned_patient(patient.patient_id, patient.patient_name)


@router.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """Simple health-check endpoint."""
    return {"status": "ok"}


app.include_router(router)


def main() -> None:
    """Run the development web server."""
    uvicorn.run("rsna_badge2study.main:app", host="127.0.0.1", port=8000, reload=True)


if __name__ == "__main__":
    main()
