"""Combined DICOM Modality Worklist and Storage SCP."""
from __future__ import annotations

import fnmatch
import logging
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydicom.dataset import Dataset
from pydicom.uid import UID
from pynetdicom import AE, evt
from pynetdicom.presentation import StoragePresentationContexts
from pynetdicom.sop_class import ModalityWorklistInformationFind

from rsna_badge2study.config import settings
from rsna_badge2study.ai_analysis import note_received_instance

LOGGER = logging.getLogger(__name__)
_ACCESSION_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,15}\Z")


def _matches(value: str | None, query: Any) -> bool:
    """Apply simple DICOM single-value or wildcard matching to a text value."""
    if query is None or str(query) == "":
        return True
    expected = str(query).strip()
    actual = (value or "").strip()
    if "*" in expected or "?" in expected:
        return fnmatch.fnmatchcase(actual.casefold(), expected.casefold())
    return actual.casefold() == expected.casefold()


def _date_matches(value: str | None, query: Any) -> bool:
    """Match a DICOM DA value, including inclusive YYYYMMDD-YYYYMMDD ranges."""
    if query is None or str(query) == "":
        return True
    requested = str(query).strip()
    actual = value or ""
    if "-" in requested:
        start, end = requested.split("-", 1)
        return (not start or actual >= start) and (not end or actual <= end)
    return actual == requested


def _query_values(identifier: Dataset) -> tuple[str, str, str, str]:
    """Extract common matching keys from the MWL query identifier."""
    steps = getattr(identifier, "ScheduledProcedureStepSequence", None)
    step = steps[0] if steps else Dataset()
    return (
        str(getattr(identifier, "PatientID", "") or ""),
        str(getattr(identifier, "AccessionNumber", "") or ""),
        str(getattr(step, "Modality", "") or ""),
        str(getattr(step, "ScheduledProcedureStepStartDate", "") or ""),
    )


def _row_matches(row: sqlite3.Row, identifier: Dataset) -> bool:
    """Check supported MWL matching keys against one worklist row."""
    patient_id, accession, modality, scheduled_date = _query_values(identifier)
    return (
        _matches(row["patient_id"], patient_id)
        and _matches(row["accession_number"], accession)
        and _matches(row["modality"], modality)
        and _date_matches(row["scheduled_start_date"], scheduled_date)
    )


def build_worklist_response(row: sqlite3.Row) -> Dataset:
    """Build a standard MWL response dataset for one stored worklist row."""
    response = Dataset()
    response.SpecificCharacterSet = "ISO_IR 192"
    response.PatientID = row["patient_id"]
    response.PatientName = row["patient_name"] or ""
    response.PatientBirthDate = row["patient_birth_date"] or ""
    response.PatientSex = row["patient_sex"] or settings.patient_sex
    response.AccessionNumber = row["accession_number"] or ""
    response.StudyID = row["study_id"] or ""
    response.StudyInstanceUID = row["study_instance_uid"] or ""
    response.RequestedProcedureID = row["requested_procedure_id"] or ""
    response.RequestedProcedureDescription = row["requested_procedure_description"] or ""

    step = Dataset()
    step.Modality = row["modality"] or settings.modality
    step.ScheduledStationAETitle = (
        row["scheduled_station_ae_title"] or settings.scheduled_station_ae_title
    )
    step.ScheduledProcedureStepStartDate = row["scheduled_start_date"] or ""
    step.ScheduledProcedureStepStartTime = row["scheduled_start_time"] or ""
    step.ScheduledProcedureStepID = row["scheduled_procedure_step_id"] or ""
    step.ScheduledProcedureStepDescription = row["requested_procedure_description"] or ""
    response.ScheduledProcedureStepSequence = [step]
    return response


def handle_worklist_find(event: Any) -> Iterator[tuple[int, Dataset | None]]:
    """Handle a C-FIND request against the SQLite worklist."""
    identifier = event.identifier
    if identifier is None:
        yield 0xA900, None
        return

    path: Path = settings.database
    try:
        with sqlite3.connect(path) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute("SELECT * FROM worklist_items ORDER BY id").fetchall()

        for row in rows:
            if event.is_cancelled:
                yield 0xFE00, None
                return
            if _row_matches(row, identifier):
                yield 0xFF00, build_worklist_response(row)
    except Exception:
        LOGGER.exception("Error while processing DICOM MWL C-FIND request")
        yield 0xC000, None


def store_dicom_instance(
    dataset: Dataset,
    file_meta: Dataset,
    storage_directory: Path | None = None,
) -> Path:
    """Persist one received DICOM instance under its Accession Number directory."""
    accession_number = str(getattr(dataset, "AccessionNumber", "") or "").strip()
    instance_uid = str(getattr(dataset, "SOPInstanceUID", "") or "").strip()

    # Restrict path components to a safe subset; never trust values from network datasets.
    if not _ACCESSION_PATTERN.fullmatch(accession_number):
        raise ValueError("Missing or unsafe DICOM Accession Number")
    if not instance_uid or not UID(instance_uid).is_valid:
        raise ValueError("Missing or invalid DICOM SOP Instance UID")

    root = storage_directory or settings.dicom_storage_directory
    destination_directory = root / accession_number
    destination_directory.mkdir(parents=True, exist_ok=True)

    dataset.file_meta = file_meta
    destination = destination_directory / f"{instance_uid}.dcm"
    dataset.save_as(destination, write_like_original=False)
    return destination


def handle_store(event: Any) -> int:
    """Handle a C-STORE request and persist the received DICOM instance."""
    try:
        dataset = event.dataset
        file_meta = event.file_meta
        path = store_dicom_instance(dataset, file_meta)
        note_received_instance(str(dataset.AccessionNumber))
        LOGGER.info(
            "Stored DICOM instance: accession=%s sop_instance_uid=%s path=%s",
            dataset.AccessionNumber, dataset.SOPInstanceUID, path,
        )
        return 0x0000
    except ValueError:
        LOGGER.warning("Rejected C-STORE instance with missing/invalid identifiers", exc_info=True)
        return 0xC000
    except Exception:
        LOGGER.exception("Could not persist DICOM C-STORE instance")
        return 0xA700


def start_dicom_server():
    """Start one non-blocking DICOM SCP supporting MWL C-FIND and Storage C-STORE."""
    ae = AE(ae_title=settings.mwl_ae_title)
    ae.add_supported_context(ModalityWorklistInformationFind)

    # Advertise the standard Storage SOP Classes supported by pynetdicom.
    for context in StoragePresentationContexts:
        ae.add_supported_context(context.abstract_syntax, context.transfer_syntax)

    handlers = [
        (evt.EVT_C_FIND, handle_worklist_find),
        (evt.EVT_C_STORE, handle_store),
    ]
    LOGGER.info(
        "Starting DICOM MWL/Storage SCP on %s:%s (AE Title: %s)",
        settings.mwl_host, settings.mwl_port, settings.mwl_ae_title,
    )
    return ae.start_server(
        (settings.mwl_host, settings.mwl_port),
        block=False,
        evt_handlers=handlers,
    )
