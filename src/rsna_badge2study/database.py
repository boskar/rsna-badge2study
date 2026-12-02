"""SQLite database setup and worklist persistence."""
import hashlib
import secrets
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from pydicom.uid import generate_uid

from rsna_badge2study.config import settings


BIRTH_DATE_START = date(1950, 1, 1)
BIRTH_DATE_END = date(2025, 12, 31)


def _birth_date_for_patient(patient_id: str) -> str:
    """Derive a deterministic, valid proof-of-concept birth date from PatientID."""
    digest = hashlib.sha256(patient_id.encode("utf-8")).digest()
    days_in_range = (BIRTH_DATE_END - BIRTH_DATE_START).days + 1
    day_offset = int.from_bytes(digest, byteorder="big") % days_in_range
    return (BIRTH_DATE_START + timedelta(days=day_offset)).strftime("%Y%m%d")


def initialize_database(database_path: Path | None = None) -> None:
    """Create or migrate the SQLite worklist schema."""
    path = database_path or settings.database
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS worklist_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                patient_name TEXT,
                patient_birth_date TEXT,
                patient_sex TEXT,
                accession_number TEXT,
                study_id TEXT,
                study_instance_uid TEXT,
                requested_procedure_id TEXT,
                requested_procedure_description TEXT,
                modality TEXT,
                scheduled_station_ae_title TEXT,
                scheduled_procedure_step_id TEXT,
                scheduled_start_datetime TEXT,
                scheduled_start_date TEXT,
                scheduled_start_time TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        existing_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(worklist_items)")
        }
        migrations = {
            "study_id": "TEXT",
            "scheduled_start_date": "TEXT",
            "scheduled_start_time": "TEXT",
            "patient_birth_date": "TEXT",
            "patient_sex": "TEXT",
            "study_instance_uid": "TEXT",
            "requested_procedure_id": "TEXT",
            "scheduled_procedure_step_id": "TEXT",
        }
        for column, sql_type in migrations.items():
            if column not in existing_columns:
                connection.execute(f"ALTER TABLE worklist_items ADD COLUMN {column} {sql_type}")

        # Backfill older proof-of-concept rows so MWL can return stable identifiers and demographics.
        rows = connection.execute(
            """SELECT id, patient_id, accession_number
               FROM worklist_items"""
        ).fetchall()
        for row in rows:
            accession = row[2] or ""
            connection.execute(
                """UPDATE worklist_items SET
                    patient_birth_date = ?,
                    patient_sex = COALESCE(NULLIF(patient_sex, ''), ?),
                    study_instance_uid = COALESCE(NULLIF(study_instance_uid, ''), ?),
                    requested_procedure_id = COALESCE(NULLIF(requested_procedure_id, ''), ?),
                    scheduled_procedure_step_id = COALESCE(NULLIF(scheduled_procedure_step_id, ''), ?),
                    scheduled_station_ae_title = COALESCE(NULLIF(scheduled_station_ae_title, ''), ?)
                   WHERE id = ?""",
                (
                    _birth_date_for_patient(row[1]), settings.patient_sex, generate_uid(),
                    accession, accession, settings.scheduled_station_ae_title,
                    row[0],
                ),
            )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS study_analysis (
                accession_number TEXT PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'receiving',
                report TEXT,
                error_message TEXT,
                model TEXT,
                prompt_version TEXT,
                image_count INTEGER NOT NULL DEFAULT 0,
                last_received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                stable_at TEXT,
                completed_at TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_worklist_patient_id
            ON worklist_items (patient_id)
        """)
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_worklist_accession_number
            ON worklist_items (accession_number) WHERE accession_number IS NOT NULL
        """)


def _new_accession_number() -> str:
    """Return a ten-character DICOM SH identifier in the requested RSNA format."""
    return f"RSNA{secrets.randbelow(1_000_000):06d}"


def save_scanned_patient(
    patient_id: str, patient_name: str, database_path: Path | None = None
) -> dict[str, str | int]:
    """Persist a scanned patient and its initial DICOM worklist attributes."""
    path = database_path or settings.database
    path.parent.mkdir(parents=True, exist_ok=True)
    study_date = date.today().strftime("%Y%m%d")
    study_time = "090000"
    birth_date = _birth_date_for_patient(patient_id)
    study_instance_uid = generate_uid()

    with sqlite3.connect(path) as connection:
        for _ in range(20):
            accession_number = _new_accession_number()
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO worklist_items (
                        patient_id, patient_name, patient_birth_date, patient_sex,
                        accession_number, study_id, study_instance_uid,
                        requested_procedure_id, requested_procedure_description,
                        modality, scheduled_station_ae_title, scheduled_procedure_step_id,
                        scheduled_start_datetime, scheduled_start_date, scheduled_start_time
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        patient_id, patient_name, birth_date, settings.patient_sex,
                        accession_number, accession_number, study_instance_uid,
                        accession_number, settings.study_description, settings.modality,
                        settings.scheduled_station_ae_title, accession_number,
                        f"{study_date}T{study_time}", study_date, study_time,
                    ),
                )
                return {
                    "id": int(cursor.lastrowid),
                    "patient_id": patient_id,
                    "patient_name": patient_name,
                    "patient_birth_date": birth_date,
                    "patient_sex": settings.patient_sex,
                    "accession_number": accession_number,
                    "study_id": accession_number,
                    "study_instance_uid": study_instance_uid,
                    "requested_procedure_id": accession_number,
                    "requested_procedure_description": settings.study_description,
                    "modality": settings.modality,
                    "scheduled_station_ae_title": settings.scheduled_station_ae_title,
                    "scheduled_procedure_step_id": accession_number,
                    "scheduled_start_date": study_date,
                    "scheduled_start_time": study_time,
                }
            except sqlite3.IntegrityError as error:
                if "accession_number" not in str(error):
                    raise
        raise RuntimeError("Could not generate a unique Accession Number after 20 attempts")
