"""SQLite database setup and worklist persistence."""
import sqlite3
from pathlib import Path
from rsna_badge2study.config import settings

def initialize_database(database_path: Path | None = None) -> None:
    """Create the SQLite database and the initial worklist table."""
    path = database_path or settings.database
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS worklist_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                patient_name TEXT,
                accession_number TEXT,
                requested_procedure_description TEXT,
                modality TEXT,
                scheduled_station_ae_title TEXT,
                scheduled_start_datetime TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_worklist_patient_id
            ON worklist_items (patient_id)
        """)

def save_scanned_patient(patient_id: str, patient_name: str, database_path: Path | None = None) -> int:
    """Store a scanned patient identity as a worklist row and return its ID."""
    path = database_path or settings.database
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        cursor = connection.execute(
            "INSERT INTO worklist_items (patient_id, patient_name) VALUES (?, ?)",
            (patient_id, patient_name),
        )
        return int(cursor.lastrowid)
