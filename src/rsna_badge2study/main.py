"""FastAPI application entry point."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from io import BytesIO
import logging
from pathlib import Path
import re
import sqlite3

import numpy as np
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel
import pydicom
import uvicorn

from rsna_badge2study.config import settings
from rsna_badge2study.ai_analysis import analyze_study, get_study_analysis, resume_pending_studies
from rsna_badge2study.database import initialize_database, save_scanned_patient
from rsna_badge2study.mwl_server import start_dicom_server
from rsna_badge2study.qr_parser import parse_badge_qr

LOGGER = logging.getLogger(__name__)
_TEMPLATE_DIR = Path(__file__).parent / "templates"
router = APIRouter(prefix=settings.app_base_path)
_ACCESSION_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,15}\Z")
_UID_PATTERN = re.compile(r"[0-9]+(?:\.[0-9]+)*\Z")


class ScanRequest(BaseModel):
    """Raw QR payload submitted by the browser scanner."""
    payload: str


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize persistence and start/stop the combined DICOM SCP."""
    initialize_database()
    settings.dicom_storage_directory.mkdir(parents=True, exist_ok=True)
    dicom_server = start_dicom_server()
    resume_pending_studies()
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


@router.get("/performed-studies", include_in_schema=False)
async def performed_studies_page() -> FileResponse:
    """Serve the performed studies browser."""
    return FileResponse(_TEMPLATE_DIR / "performed_studies.html")


@router.get("/worklist-management", include_in_schema=False)
async def worklist_management_page() -> FileResponse:
    """Serve the scheduled worklist management page."""
    return FileResponse(_TEMPLATE_DIR / "worklist_management.html")


@router.get("/api/worklist", tags=["worklist"])
async def list_worklist_items() -> list[dict]:
    """Return scheduled worklist entries for management."""
    if not settings.database.exists():
        return []
    with sqlite3.connect(settings.database) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """SELECT id, patient_id, patient_name, accession_number, modality,
                      requested_procedure_description, scheduled_station_ae_title,
                      scheduled_start_date, scheduled_start_time
               FROM worklist_items
               ORDER BY scheduled_start_date, scheduled_start_time, id"""
        ).fetchall()
    return [dict(row) for row in rows]


@router.delete("/api/worklist/{item_id}", tags=["worklist"])
async def delete_worklist_item(item_id: int) -> dict[str, int | str]:
    """Delete one scheduled worklist entry by its database identifier."""
    with sqlite3.connect(settings.database) as connection:
        cursor = connection.execute("DELETE FROM worklist_items WHERE id = ?", (item_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Worklist item not found")
    return {"deleted_id": item_id, "status": "deleted"}


@router.post("/api/scan", tags=["scan"])
async def scan_badge(request: ScanRequest) -> dict[str, str | int]:
    """Parse a badge QR code and store its initial DICOM worklist entry."""
    try:
        patient = parse_badge_qr(request.payload)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return save_scanned_patient(patient.patient_id, patient.patient_name)


def _read_study_summary(directory: Path, accession_number: str) -> dict | None:
    """Read metadata from stored instances and aggregate one performed study."""
    instances = []
    study_metadata = None
    for file_path in sorted(directory.glob("*.dcm")):
        try:
            dataset = pydicom.dcmread(file_path, stop_before_pixels=True)
            if str(getattr(dataset, "AccessionNumber", "") or "") != accession_number:
                continue
            instance_uid = str(getattr(dataset, "SOPInstanceUID", "") or "")
            if not _UID_PATTERN.fullmatch(instance_uid):
                continue
            if study_metadata is None:
                study_metadata = {
                    "patient_name": str(getattr(dataset, "PatientName", "") or ""),
                    "study_date": str(getattr(dataset, "StudyDate", "") or ""),
                    "study_time": str(getattr(dataset, "StudyTime", "") or ""),
                }
            instances.append({
                "sop_instance_uid": instance_uid,
                "preview_url": (
                    f"{settings.app_base_path}/api/performed-studies/"
                    f"{accession_number}/instances/{instance_uid}/preview"
                ),
            })
        except (OSError, ValueError, pydicom.errors.InvalidDicomError):
            LOGGER.warning("Skipping unreadable DICOM file %s", file_path, exc_info=True)

    if not instances or study_metadata is None:
        return None
    return {
        "patient_name": study_metadata["patient_name"],
        "accession_number": accession_number,
        "study_date": study_metadata["study_date"],
        "study_time": study_metadata["study_time"],
        "image_count": len(instances),
        "analysis": get_study_analysis(accession_number),
        "instances": instances,
    }


@router.get("/api/performed-studies", tags=["performed-studies"])
async def list_performed_studies() -> list[dict]:
    """List studies represented by DICOM instances received by the Storage SCP."""
    root = settings.dicom_storage_directory
    if not root.exists():
        return []
    studies = []
    for directory in root.iterdir():
        if not directory.is_dir() or not _ACCESSION_PATTERN.fullmatch(directory.name):
            continue
        summary = _read_study_summary(directory, directory.name)
        if summary:
            studies.append(summary)
    studies.sort(
        key=lambda study: (study["study_date"], study["study_time"], study["accession_number"]),
        reverse=True,
    )
    return studies


def _dicom_preview(dataset: pydicom.Dataset) -> bytes:
    """Convert the first frame of a DICOM image to a browser-friendly PNG preview."""
    pixels = dataset.pixel_array
    if pixels.ndim >= 3 and getattr(dataset, "NumberOfFrames", 1) > 1:
        pixels = pixels[0]

    photometric = str(getattr(dataset, "PhotometricInterpretation", "MONOCHROME2"))
    if pixels.ndim == 2:
        pixels = pixels.astype(np.float32)
        finite = pixels[np.isfinite(pixels)]
        if finite.size == 0:
            raise ValueError("DICOM pixel data contains no finite values")
        low, high = np.percentile(finite, (0.5, 99.5))
        if high <= low:
            high = low + 1
        pixels = np.clip((pixels - low) * (255.0 / (high - low)), 0, 255).astype(np.uint8)
        if photometric == "MONOCHROME1":
            pixels = 255 - pixels
        image = Image.fromarray(pixels, mode="L")
    else:
        if pixels.ndim == 3 and pixels.shape[-1] not in (3, 4):
            pixels = pixels[0]
        pixels = pixels.astype(np.float32)
        low, high = np.nanpercentile(pixels, (0.5, 99.5))
        if high <= low:
            high = low + 1
        pixels = np.clip((pixels - low) * (255.0 / (high - low)), 0, 255).astype(np.uint8)
        image = Image.fromarray(pixels)
    image.thumbnail((1200, 1200))
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


@router.get(
    "/api/performed-studies/{accession_number}/instances/{instance_uid}/preview",
    tags=["performed-studies"],
)
async def performed_study_preview(accession_number: str, instance_uid: str) -> StreamingResponse:
    """Return a PNG preview generated from the stored DICOM instance."""
    if not _ACCESSION_PATTERN.fullmatch(accession_number) or not _UID_PATTERN.fullmatch(instance_uid):
        raise HTTPException(status_code=404, detail="DICOM instance not found")
    file_path = settings.dicom_storage_directory / accession_number / f"{instance_uid}.dcm"
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="DICOM instance not found")
    try:
        dataset = pydicom.dcmread(file_path)
        if str(getattr(dataset, "AccessionNumber", "") or "") != accession_number:
            raise HTTPException(status_code=404, detail="DICOM instance not found")
        png = _dicom_preview(dataset)
    except HTTPException:
        raise
    except Exception as error:
        LOGGER.exception("Could not generate preview for %s", file_path)
        raise HTTPException(
            status_code=415,
            detail="This DICOM image cannot be decoded by the installed pixel data handlers.",
        ) from error
    return StreamingResponse(BytesIO(png), media_type="image/png")


@router.post("/api/performed-studies/{accession_number}/analyze", tags=["performed-studies"])
async def retry_study_analysis(accession_number: str) -> dict:
    """Manually retry AI analysis for a received study."""
    if not _ACCESSION_PATTERN.fullmatch(accession_number):
        raise HTTPException(status_code=404, detail="Study not found")
    if not (settings.dicom_storage_directory / accession_number).is_dir():
        raise HTTPException(status_code=404, detail="Study not found")
    if not settings.ai_enabled:
        raise HTTPException(status_code=409, detail="AI analysis is disabled")
    import threading
    threading.Thread(target=analyze_study, args=(accession_number,), daemon=True).start()
    return {"status": "processing", "accession_number": accession_number}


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
