"""SQLite database setup and initial worklist schema."""

import os
import sqlite3
from pathlib import Path

DEFAULT_DATABASE_PATH = Path("data/rsna_badge2study.sqlite3")


def get_database_path() -> Path:
    """Return the configured SQLite path."""
    return Path(os.getenv("RSNA_BADGE2STUDY_DATABASE", str(DEFAULT_DATABASE_PATH)))


def initialize_database(database_path: Path | None = None) -> None:
    """Create the SQLite database and the initial worklist table."""
    path = database_path or get_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(path) as connection:
        connection.execute(
            """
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
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_worklist_patient_id
            ON worklist_items (patient_id)
            """
        )
