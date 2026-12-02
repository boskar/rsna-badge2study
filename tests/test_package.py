"""Tests for DICOM worklist persistence."""
import sqlite3
from datetime import date
from rsna_badge2study.config import Settings
from rsna_badge2study.database import initialize_database, save_scanned_patient


def test_study_description_defaults_to_ultrasound() -> None:
    config = Settings(_env_file=None)
    assert config.study_description == "Ultrasound"


def test_study_description_obeys_dicom_lo_length_limit() -> None:
    assert Settings(_env_file=None, study_description="X" * 64).study_description == "X" * 64
    try:
        Settings(_env_file=None, study_description="X" * 65)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected a validation error for a DICOM LO value over 64 chars")


def test_database_initialization_creates_worklist_table(tmp_path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    with sqlite3.connect(database_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(worklist_items)")}
    assert {"patient_id", "patient_name", "accession_number", "study_id", "modality",
            "requested_procedure_description", "scheduled_start_date", "scheduled_start_time"} <= columns


def test_initialize_database_migrates_existing_schema(tmp_path) -> None:
    database_path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute("""CREATE TABLE worklist_items (
            id INTEGER PRIMARY KEY, patient_id TEXT NOT NULL, patient_name TEXT,
            accession_number TEXT, requested_procedure_description TEXT, modality TEXT,
            scheduled_station_ae_title TEXT, scheduled_start_datetime TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
    initialize_database(database_path)
    with sqlite3.connect(database_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(worklist_items)")}
    assert {"study_id", "scheduled_start_date", "scheduled_start_time"} <= columns


def test_save_scanned_patient_creates_dicom_fields(tmp_path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    saved = save_scanned_patient("206642", "Bozek^Oskar", database_path)
    assert saved["patient_id"] == "206642"
    assert saved["patient_name"] == "Bozek^Oskar"
    assert len(str(saved["accession_number"])) == 10
    assert str(saved["accession_number"]).startswith("RSNA")
    assert saved["study_id"] == saved["accession_number"]
    assert saved["modality"] == "US"
    assert saved["requested_procedure_description"] == "Ultrasound"
    assert saved["scheduled_start_date"] == date.today().strftime("%Y%m%d")
    assert saved["scheduled_start_time"] == "090000"
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT accession_number, study_id, requested_procedure_description, modality, "
            "scheduled_start_date, scheduled_start_time FROM worklist_items WHERE id = ?",
            (saved["id"],)
        ).fetchone()
    assert row == (saved["accession_number"], saved["accession_number"], "Ultrasound", "US",
                   date.today().strftime("%Y%m%d"), "090000")
