"""Study-idle detection and optional OpenAI image analysis."""
from __future__ import annotations

import base64
from io import BytesIO
import json
import logging
from pathlib import Path
import sqlite3
import threading
import urllib.request

import numpy as np
from PIL import Image
import pydicom

from rsna_badge2study.config import settings

LOGGER = logging.getLogger(__name__)
PROMPT_VERSION = "ultrasound-research-review-v1"
PROMPT = """This is an ultrasound study of my patient. Make me a comprehensive report out of those pictures.

Prepare a structured research/educational image review in professional medical English. Treat all supplied images as one examination. Do not invent anatomy, findings, measurements, clinical history, image orientation, or acquisition details. Describe only what is actually visible. Distinguish direct visual observations from interpretation. Explicitly state when images are unclear, incomplete, technically limited, or insufficient for a conclusion. Do not infer normality from structures not adequately shown. Report measurements only when clearly displayed. No clinical history or indication has been provided.

Use these sections:
1. Examination Overview
2. Technical Assessment
3. Findings
4. Summary of Relevant Findings
5. Impression
6. Limitations and Uncertainties
7. Suggested Additional Imaging or Review

Be comprehensive but cautious. This is an AI-generated research/educational interpretation, not a diagnostic report or substitute for review by a qualified clinician."""
_TIMERS: dict[str, threading.Timer] = {}
_LOCK = threading.Lock()


def _connect():
    connection = sqlite3.connect(settings.database, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def note_received_instance(accession: str) -> None:
    """Record C-STORE and restart the study quiet-period timer."""
    with _connect() as connection:
        connection.execute(
            """INSERT INTO study_analysis (accession_number, status, last_received_at, updated_at)
               VALUES (?, 'receiving', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
               ON CONFLICT(accession_number) DO UPDATE SET
               status='receiving', last_received_at=CURRENT_TIMESTAMP,
               stable_at=NULL, updated_at=CURRENT_TIMESTAMP""", (accession,)
        )
    with _LOCK:
        old = _TIMERS.pop(accession, None)
        if old:
            old.cancel()
        timer = threading.Timer(max(1, settings.study_stable_seconds), _mark_stable, (accession,))
        timer.daemon = True
        _TIMERS[accession] = timer
        timer.start()


def _mark_stable(accession: str) -> None:
    with _LOCK:
        _TIMERS.pop(accession, None)
    status = "pending_analysis" if settings.ai_enabled else "stable"
    with _connect() as connection:
        connection.execute(
            "UPDATE study_analysis SET status=?, stable_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE accession_number=?",
            (status, accession)
        )
    if settings.ai_enabled:
        analyze_study(accession)


def _png_bytes(path: Path) -> bytes:
    """Create a normalized PNG from one DICOM instance for image input."""
    ds = pydicom.dcmread(path)
    pixels = ds.pixel_array
    if pixels.ndim >= 3 and int(getattr(ds, "NumberOfFrames", 1)) > 1:
        pixels = pixels[0]
    if pixels.ndim == 2:
        pixels = pixels.astype(np.float32)
        finite = pixels[np.isfinite(pixels)]
        if finite.size == 0:
            raise ValueError("No finite pixel values")
        low, high = np.percentile(finite, (0.5, 99.5))
        if high <= low:
            high = low + 1
        pixels = np.clip((pixels - low) * 255 / (high - low), 0, 255).astype(np.uint8)
        if str(getattr(ds, "PhotometricInterpretation", "")) == "MONOCHROME1":
            pixels = 255 - pixels
        image = Image.fromarray(pixels, mode="L")
    else:
        if pixels.ndim == 3 and pixels.shape[-1] not in (3, 4):
            pixels = pixels[0]
        pixels = pixels.astype(np.float32)
        low, high = np.nanpercentile(pixels, (0.5, 99.5))
        if high <= low:
            high = low + 1
        pixels = np.clip((pixels - low) * 255 / (high - low), 0, 255).astype(np.uint8)
        image = Image.fromarray(pixels)
    image.thumbnail((settings.ai_max_image_dimension, settings.ai_max_image_dimension))
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _read_api_key() -> str:
    key_path = settings.ai_api_key_file
    if not key_path.is_file():
        raise RuntimeError(f"OpenAI API key file not found: {key_path}")
    key = key_path.read_text(encoding="utf-8").strip()
    if not key:
        raise RuntimeError("OpenAI API key file is empty")
    return key


def analyze_study(accession: str) -> None:
    """Submit every image in a stable study in one Responses API request."""
    with _connect() as connection:
        connection.execute(
            "UPDATE study_analysis SET status='processing', error_message=NULL, updated_at=CURRENT_TIMESTAMP WHERE accession_number=?",
            (accession,)
        )
    try:
        if settings.ai_provider.lower() != "openai":
            raise RuntimeError(f"Unsupported AI provider: {settings.ai_provider}")
        paths = sorted((settings.dicom_storage_directory / accession).glob("*.dcm"))
        if not paths:
            raise RuntimeError("No DICOM instances found")
        if len(paths) > settings.ai_max_images:
            raise RuntimeError(f"Study has {len(paths)} images; limit is {settings.ai_max_images}")
        content = [{"type": "input_text", "text": PROMPT}]
        for path in paths:
            encoded = base64.b64encode(_png_bytes(path)).decode("ascii")
            content.append({
                "type": "input_image",
                "image_url": "data:image/png;base64," + encoded,
                "detail": "high"
            })
        body = json.dumps({
            "model": settings.ai_model,
            "input": [{"role": "user", "content": content}]
        }).encode("utf-8")
        request = urllib.request.Request(
            "https://api.openai.com/v1/responses", data=body,
            headers={"Authorization": "Bearer " + _read_api_key(), "Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(request, timeout=settings.ai_request_timeout_seconds) as response:
            result = json.loads(response.read().decode("utf-8"))
        report = "\n\n".join(
            part.get("text", "")
            for item in result.get("output", []) if item.get("type") == "message"
            for part in item.get("content", []) if part.get("type") == "output_text"
        ).strip()
        if not report:
            raise RuntimeError("Responses API returned no output text")
        with _connect() as connection:
            connection.execute(
                """UPDATE study_analysis SET status='completed', report=?, error_message=NULL,
                   model=?, prompt_version=?, image_count=?, completed_at=CURRENT_TIMESTAMP,
                   updated_at=CURRENT_TIMESTAMP WHERE accession_number=?""",
                (report, settings.ai_model, PROMPT_VERSION, len(paths), accession)
            )
    except Exception as error:
        LOGGER.exception("AI analysis failed for accession %s", accession)
        with _connect() as connection:
            connection.execute(
                """UPDATE study_analysis SET status='failed', error_message=?, model=?,
                   prompt_version=?, updated_at=CURRENT_TIMESTAMP WHERE accession_number=?""",
                (str(error)[:2000], settings.ai_model, PROMPT_VERSION, accession)
            )


def get_study_analysis(accession: str) -> dict:
    with _connect() as connection:
        row = connection.execute(
            """SELECT status, report, error_message, model, image_count, stable_at, completed_at
               FROM study_analysis WHERE accession_number=?""", (accession,)
        ).fetchone()
    return dict(row) if row else {"status": "not_analyzed", "report": None, "error_message": None}


def resume_pending_studies() -> None:
    """Recover studies interrupted by an application restart."""
    with _connect() as connection:
        rows = connection.execute(
            "SELECT accession_number, status FROM study_analysis WHERE status IN ('receiving', 'pending_analysis', 'processing')"
        ).fetchall()
    for row in rows:
        accession = row["accession_number"]
        if row["status"] == "receiving":
            note_received_instance(accession)
        elif settings.ai_enabled:
            threading.Thread(target=analyze_study, args=(accession,), daemon=True).start()
        else:
            with _connect() as connection:
                connection.execute(
                    "UPDATE study_analysis SET status='stable', updated_at=CURRENT_TIMESTAMP WHERE accession_number=?",
                    (accession,)
                )
