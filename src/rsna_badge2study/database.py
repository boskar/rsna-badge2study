"""SQLite database setup and worklist persistence."""
import secrets
import sqlite3
from datetime import date
from pathlib import Path
from rsna_badge2study.config import settings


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
                accession_number TEXT,
                study_id TEXT,
                requested_procedure_description TEXT,
                modality TEXT,
                scheduled_station_ae_title TEXT,
                scheduled_start_datetime TEXT,
                scheduled_start_date TEXT,
                scheduled_start_time TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        existing_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(worklist_items)")
        }
        for column in ("study_id", "scheduled_start_date", "scheduled_start_time"):
            if column not in existing_columns:
                connection.execute(f"ALTER TABLE worklist_items ADD COLUMN {column} TEXT")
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

    with sqlite3.connect(path) as connection:
        for _ in range(20):
            accession_number = _new_accession_number()
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO worklist_items (
                        patient_id, patient_name, accession_number, study_id,
                        requested_procedure_description, modality,
                        scheduled_start_datetime, scheduled_start_date, scheduled_start_time
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        patient_id, patient_name, accession_number, accession_number,
                        settings.study_description, settings.modality,
                        f"{study_date}T{study_time}", study_date, study_time,
                    ),
                )
                return {
                    "id": int(cursor.lastrowid),
                    "patient_id": patient_id,
                    "patient_name": patient_name,
                    "accession_number": accession_number,
                    "study_id": accession_number,
                    "requested_procedure_description": settings.study_description,
                    "modality": settings.modality,
                    "scheduled_start_date": study_date,
                    "scheduled_start_time": study_time,
                }
            except sqlite3.IntegrityError as error:
                if "accession_number" not in str(error):
                    raise
        raise RuntimeError("Could not generate a unique Accession Number after 20 attempts")
